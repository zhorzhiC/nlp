"""Generate an inspectable analysis of measured outputs without an LLM judge."""
from collections import Counter
import json
from pathlib import Path
import sys
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from backend.config import DATA, REPORTS
from backend.corpus import load_corpus, cases_for_split

report = json.loads((REPORTS / "results.json").read_text(encoding="utf-8"))
evaluation_corpus = load_corpus()
if evaluation_corpus["sha256"] != report["corpus_sha256"]:
    evaluation_corpus = load_corpus(DATA / "evaluation_baseline")
corpus_description = (f'{len(evaluation_corpus["papers"])} статей' if evaluation_corpus["sha256"] == report["corpus_sha256"]
                      else f'версия {report["corpus_sha256"]}')
records = json.loads((REPORTS / "runs" / report["fingerprint"][:20] / "test_predictions.json").read_text(encoding="utf-8"))
cases = {case["id"]: case for case in cases_for_split("test", load_corpus())}
selection = {}
for split in ("dev", "test"):
    available = cases_for_split(split, load_corpus())
    selection[split] = {"all_questions": len(available), "non_text_evidence_ids": [c["id"] for c in available if c["non_text_evidence"]],
                        "unmapped_text_evidence_ids": [c["id"] for c in available if c["answerable"] and not c["non_text_evidence"] and not any(c["evidence_sets"])]}
(REPORTS / "evaluation_selection.json").write_text(json.dumps(selection, indent=2), encoding="utf-8")
classified = []
for record in records:
    case = cases[record["id"]]
    retrieved = {pid for hit in record["retrieval"]["hits"] for pid in hit["paragraph_ids"]}
    labels = []
    if record["generation"].get("generation_error"):
        labels.append("Некорректный JSON или Unicode в ответе модели")
    if case["answerable"] and not any(retrieved.intersection(evidence) for evidence in case["evidence_sets"]):
        labels.append("Эталонные абзацы не найдены")
    if record["generation"].get("rejected_citations"):
        labels.append("Цитата или идентификатор не прошли проверку")
    if case["answerable"] and record["generation"]["unanswerable"]:
        labels.append("Отказ на вопрос с эталонным ответом")
    if not case["answerable"] and not record["generation"]["unanswerable"] and not record["generation"].get("generation_error"):
        labels.append("Ответ на вопрос без ответа в разметке")
    if record["scores"]["Answer F1"] < .5 and not record["generation"]["unanswerable"]:
        labels.append("Низкое лексическое совпадение ответа")
    if record["scores"]["Evidence F1"] < .5:
        labels.append("Низкое совпадение выбранных доказательств")
    if labels:
        classified.append({"id": record["id"], "method": record["method"], "question": record["question"],
                           "answer": record["prediction"]["answer"], "categories": labels, "scores": record["scores"],
                           "reference_answers": case["answers"], "sources": record["generation"]["sources"]})
counts = Counter(label for record in classified for label in record["categories"])
(REPORTS / "error_analysis.json").write_text(json.dumps({"counts": dict(counts), "cases": classified}, ensure_ascii=False, indent=2), encoding="utf-8")
lines = ["# Измеренные результаты варианта 18", "", f'Корпус поиска: {corpus_description}. Dev: {report["dev_questions"]} текстовых вопросов с найденной разметкой. Test: {report["test_count"]} вопросов, по одному ответу каждого из трёх методов.',
         "", "Поиск выполняется по всей указанной коллекции. Эталонные вопросы и доказательства относятся к англоязычным статьям QASPER; качество ответов по русскоязычным публикациям отдельно не измеряется.",
         "", "## Ответы на тестовой выборке", "", "| Метод | Размер | Answer F1 | Evidence F1 | Refusal precision | Refusal recall | Среднее время с |", "|---|---:|---:|---:|---:|---:|---:|"]
for row in report["generation"]:
    lines.append(f'| {row["method"]} | {row["chunk_size"]} | {row["Answer F1"]:.3f} | {row["Evidence F1"]:.3f} | {row["refusal_precision"]:.3f} | {row["refusal_recall"]:.3f} | {row["seconds"]:.2f} |')
if report.get("answer_format_validation"):
    validation = report["answer_format_validation"]
    lines += ["", "## Единый формат ответов да/нет", "",
              'Ответ на вопрос да/нет — строка `Yes` или `No`. Это явно задано в инструкции модели. Только самостоятельные метки `true`/`false`, `yes`/`no`, `да`/`нет` приводятся к этим строкам без обращения к эталону; разрешены внешние кавычки и конечная пунктуация. Развёрнутые фразы не обрезаются. Исходный ответ модели сохраняется в `raw_generation`; проверка цитат и отказов сохраняет приоритет.', "",
              f'До начала test правило проверено на всех {len(validation["question_ids"])} подходящих вопросах да/нет из dev каждым методом. Статус: `{validation["status"]}`. F1 на dev приведён для наблюдения; порог качества по нему не подбирался.', "",
              "| Метод | Dev: ответы / вопросы | Нарушения формата | Ошибки JSON/Unicode | Dev Answer F1 |",
              "|---|---:|---:|---:|---:|"]
    for row in validation["generation"]:
        lines.append(f'| {row["method"]} | {row["answered"]} / {row["questions"]} | {row["format_violations"]} | {row["format_failures"]} | {row["Answer F1"]:.3f} |')
    previous_path = REPORTS.parent / report["previous_report"]
    previous = json.loads(previous_path.read_text(encoding="utf-8"))
    lines += ["", "После успешной проверки выполнен новый полный прогон поиска и генерации на тех же 60 тестовых вопросах, всего 180 новых ответов. Официальный оценщик QASPER не менялся. Это повторное измерение на прежней выборке, а не новый независимый test.", "",
              "| Метод | Boolean F1 до | Boolean F1 после | Answer F1 до | Answer F1 после |",
              "|---|---:|---:|---:|---:|"]
    for row in report["generation"]:
        old = next(r for r in previous["generation"] if r["method"] == row["method"])
        lines.append(f'| {row["method"]} | {old["Answer F1 by type"]["boolean"]:.3f} | {row["Answer F1 by type"]["boolean"]:.3f} | {old["Answer F1"]:.3f} | {row["Answer F1"]:.3f} |')
    lines += ["", f'Прежние метрики и анализ: [{report["previous_report"]}]({report["previous_report"].removeprefix("reports/")}). Исходные трассы прежнего прогона сохранены в `runs/{previous["fingerprint"][:20]}/`; новые — в `runs/{report["fingerprint"][:20]}/`. Изменение инструкции может влиять и на остальные ответы, поэтому разница F1 не приписывается одной нормализации строк.']
    comparison_path = REPORTS / "answer_format_comparison.json"
    if comparison_path.exists():
        diagnostic = json.loads(comparison_path.read_text(encoding="utf-8"))
        if diagnostic["current_fingerprint"] == report["fingerprint"]:
            lines += ["", "Отдельная диагностика на старых предсказаниях: если изменить только самостоятельные метки ответа, сохранив все отказы, цитаты и прочие ответы, получаются следующие значения. Эти строки не являются новым прогоном LLM.", "",
                      "| Метод | Старые ответы: только нормализация меток, Boolean F1 | Старые ответы: только нормализация меток, Answer F1 |",
                      "|---|---:|---:|"]
            for row in diagnostic["comparison"]:
                scores = row["old_predictions_label_normalization_only"]
                lines.append(f'| {row["method"]} | {scores["Answer F1 by type"]["boolean"]:.3f} | {scores["Answer F1"]:.3f} |')
if report.get("postprocessing_replay"):
    lines += ["", "## Проверка обработки цитат", "", "Финальная проверка цитат повторно применена к тем же 180 исходным ответам модели и тем же найденным фрагментам. Новые ответы LLM не генерировались. Разрешено убрать только парные внешние кавычки или до трёх лишних знаков пунктуации в конце длинной цитаты; оставшийся текст обязан дословно присутствовать в источнике. Слова, числа и внутренняя пунктуация не меняются. Строгий исходный вариант и все исходные генерации сохранены рядом с финальными результатами.", "", "| Метод | Answer F1 без нормализации | Финальный Answer F1 | Нормализовано цитат |", "|---|---:|---:|---:|"]
    for final in report["generation"]:
        baseline = next(r for r in report["postprocessing_replay"]["strict_baseline_generation"] if r["method"] == final["method"])
        lines.append(f'| {final["method"]} | {baseline["Answer F1"]:.3f} | {final["Answer F1"]:.3f} | {final["normalized_citations"]} |')
    lines += ["", "Время включает исходные замеры поиска и генерации и измеренное время повторной обработки. Эта дополнительная проверка адаптера выполнена на уже полученных тестовых ответах; она не является новой независимой тестовой выборкой."]
lines += ["", "## Выбор конфигурации на dev", "", "| Метод | Размер | Recall@5 | MRR@5 | nDCG@5 |", "|---|---:|---:|---:|---:|"]
for method, size in report["selected_configs"].items():
    row = next(r for r in report["retrieval"] if r["method"] == method and r["chunk_size"] == size and r["k"] == 5)
    lines.append(f'| {method} | {size} | {row["recall"]:.3f} | {row["mrr"]:.3f} | {row["ndcg"]:.3f} |')
lines += ["", "## Наблюдаемые ошибки", "", "Категории основаны на сравнении трассы и разметки. Они могут пересекаться; низкий F1 сам по себе не доказывает фактическую ошибку, особенно при перефразировании.", ""]
lines += [f'Из основной оценки исключены нетекстовые случаи: dev {len(selection["dev"]["non_text_evidence_ids"])}, test {len(selection["test"]["non_text_evidence_ids"])}. Не удалось сопоставить текстовую разметку абзацам: dev {len(selection["dev"]["unmapped_text_evidence_ids"])}, test {len(selection["test"]["unmapped_text_evidence_ids"])}. Их идентификаторы сохранены в evaluation_selection.json.', ""]
for label, count in counts.most_common():
    lines.append(f"- {label}: {count} ответов.")
for label in counts:
    lines += ["", f"### {label}", ""]
    for record in [r for r in classified if label in r["categories"]][:2]:
        lines += [f'**{record["method"]}, {record["id"]}**', "", record["question"], "", f'Ответ: {record["answer"]}', "",
                  f'Answer F1: {record["scores"]["Answer F1"]:.3f}; Evidence F1: {record["scores"]["Evidence F1"]:.3f}.', ""]
        references = record["reference_answers"]
        answer = next((r.get("free_form_answer") or ", ".join(r.get("extractive_spans", [])) or ("Yes" if r.get("yes_no") else "No") for r in references if not r.get("unanswerable")), "Unanswerable")
        lines += [f"Один из эталонов: {answer}", ""]
        evidence = next((r.get("evidence", []) for r in references if r.get("evidence")), [])
        if evidence:
            lines += ["Фрагмент эталонного доказательства: " + evidence[0][:700], ""]
lines += ["## Ограничения и улучшения", "", "Сравнение проведено на сбалансированном подмножестве, а не на всём QASPER. Модель 3B и ограниченный контекст могут пропускать длинные цепочки доказательств. Точные цитаты подтверждают происхождение текста, но не достаточность вывода. Следующие проверяемые улучшения — reranking, расширение соседних абзацев, отдельный разбор таблиц и проверка утверждений. Для выбора этих улучшений нужен новый dev-эксперимент, без настройки по текущему test.", "", "![Сравнение методов](comparison.png)", ""]
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
fig, ax = plt.subplots(figsize=(7, 4.5), layout="constrained")
for method, color in (("bm25", "#e69f00"), ("dense", "#0072b2"), ("hybrid", "#009e73")):
    size = report["selected_configs"][method]
    rows = sorted([r for r in report["retrieval"] if r["method"] == method and r["chunk_size"] == size], key=lambda r: r["k"])
    ax.plot([r["k"] for r in rows], [r["recall"] for r in rows], "o-", color=color, label=f"{method}, {size} tokens")
ax.set(xlabel="k unique source paragraphs", ylabel="Recall@k", title="Development evidence coverage", xticks=[3, 5, 10], ylim=(0, 1))
ax.grid(alpha=.25)
ax.legend()
fig.savefig(REPORTS / "k_sensitivity.png", dpi=180)
plt.close(fig)
lines += ["![Влияние глубины поиска](k_sensitivity.png)", ""]
(REPORTS / "analysis.md").write_text("\n".join(lines), encoding="utf-8")
print("Analysis:", REPORTS / "analysis.md")
