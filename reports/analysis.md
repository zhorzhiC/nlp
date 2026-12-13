# Измеренные результаты варианта 18

Корпус поиска: 400 статей. Dev: 114 текстовых вопросов с найденной разметкой. Test: 60 вопросов, по одному ответу каждого из трёх методов.

Поиск выполняется по всей указанной коллекции. Эталонные вопросы и доказательства относятся к англоязычным статьям QASPER; качество ответов по русскоязычным публикациям отдельно не измеряется.

## Ответы на тестовой выборке

| Метод | Размер | Answer F1 | Evidence F1 | Refusal precision | Refusal recall | Среднее время с |
|---|---:|---:|---:|---:|---:|---:|
| bm25 | 256 | 0.266 | 0.283 | 0.159 | 1.000 | 2.20 |
| dense | 256 | 0.337 | 0.374 | 0.175 | 1.000 | 2.99 |
| hybrid | 256 | 0.338 | 0.336 | 0.184 | 1.000 | 2.56 |

## Единый формат ответов да/нет

Ответ на вопрос да/нет — строка `Yes` или `No`. Это явно задано в инструкции модели. Только самостоятельные метки `true`/`false`, `yes`/`no`, `да`/`нет` приводятся к этим строкам без обращения к эталону; разрешены внешние кавычки и конечная пунктуация. Развёрнутые фразы не обрезаются. Исходный ответ модели сохраняется в `raw_generation`; проверка цитат и отказов сохраняет приоритет.

До начала test правило проверено на всех 15 подходящих вопросах да/нет из dev каждым методом. Статус: `passed`. F1 на dev приведён для наблюдения; порог качества по нему не подбирался.

| Метод | Dev: ответы / вопросы | Нарушения формата | Ошибки JSON/Unicode | Dev Answer F1 |
|---|---:|---:|---:|---:|
| bm25 | 2 / 15 | 0 | 0 | 0.400 |
| dense | 2 / 15 | 0 | 0 | 0.400 |
| hybrid | 4 / 15 | 0 | 0 | 0.400 |

После успешной проверки выполнен новый полный прогон поиска и генерации на тех же 60 тестовых вопросах, всего 180 новых ответов. Официальный оценщик QASPER не менялся. Это повторное измерение на прежней выборке, а не новый независимый test.

| Метод | Boolean F1 до | Boolean F1 после | Answer F1 до | Answer F1 после |
|---|---:|---:|---:|---:|
| bm25 | 0.000 | 0.143 | 0.209 | 0.266 |
| dense | 0.000 | 0.333 | 0.267 | 0.337 |
| hybrid | 0.000 | 0.286 | 0.282 | 0.338 |

Прежние метрики и анализ: [reports/history/85048864cedee9a3d90c/results.json](history/85048864cedee9a3d90c/results.json). Исходные трассы прежнего прогона сохранены в `runs/85048864cedee9a3d90c/`; новые — в `runs/13f4c5734f59f5962b31/`. Изменение инструкции может влиять и на остальные ответы, поэтому разница F1 не приписывается одной нормализации строк.

Отдельная диагностика на старых предсказаниях: если изменить только самостоятельные метки ответа, сохранив все отказы, цитаты и прочие ответы, получаются следующие значения. Эти строки не являются новым прогоном LLM.

| Метод | Старые ответы: только нормализация меток, Boolean F1 | Старые ответы: только нормализация меток, Answer F1 |
|---|---:|---:|
| bm25 | 0.133 | 0.243 |
| dense | 0.143 | 0.300 |
| hybrid | 0.071 | 0.299 |

## Выбор конфигурации на dev

| Метод | Размер | Recall@5 | MRR@5 | nDCG@5 |
|---|---:|---:|---:|---:|
| bm25 | 256 | 0.295 | 0.151 | 0.182 |
| dense | 256 | 0.465 | 0.293 | 0.325 |
| hybrid | 256 | 0.408 | 0.207 | 0.248 |

## Наблюдаемые ошибки

Категории основаны на сравнении трассы и разметки. Они могут пересекаться; низкий F1 сам по себе не доказывает фактическую ошибку, особенно при перефразировании.

Из основной оценки исключены нетекстовые случаи: dev 20, test 30. Не удалось сопоставить текстовую разметку абзацам: dev 5, test 2. Их идентификаторы сохранены в evaluation_selection.json.

- Низкое совпадение выбранных доказательств: 120 ответов.
- Отказ на вопрос с эталонным ответом: 114 ответов.
- Цитата или идентификатор не прошли проверку: 78 ответов.
- Эталонные абзацы не найдены: 55 ответов.
- Низкое лексическое совпадение ответа: 27 ответов.

### Отказ на вопрос с эталонным ответом

**bm25, 2ee4ecf98ef7d02c9e4d103968098fe35f067bbb**

In the paper "Controversy in Context": what are the existing datasets for this task?

Ответ: Unanswerable

Answer F1: 0.000; Evidence F1: 0.000.

Один из эталонов: 480 concepts previously analyzed in BIBREF1, BIBREF4

Фрагмент эталонного доказательства: Dataset I consists of 480 concepts previously analyzed in BIBREF1, BIBREF4. 240 are positive examples, titles from the Wikipedia list of controversial issues, and 240 are negative examples chosen at random and exclusive of the positives. Over this dataset, we compare the methodology suggested here to those reported by BIBREF1, BIBREF4. As the latter report overall accuracy of their binary prediction, we convert our controversiality estimates to a binary classification by classifying the higher-scored half as controversial, and the lower half as non-controversial.

**bm25, 1ec0be667a6594eb2e07c50258b120e693e040a8**

In the paper "Polyglot Semantic Role Labeling": what is the monolingual baseline?

Ответ: Unanswerable

Answer F1: 0.000; Evidence F1: 0.000.

Один из эталонов: For each of the shared task languages,  they produced GloVe vectors BIBREF7 from the news, web, and Wikipedia text of the Leipzig Corpora Collection and trained 300-dimensional vectors then reduced them to 100 dimensions with principal component analysis for efficiency.

Фрагмент эталонного доказательства: We use pretrained word embeddings as input to the model. For each of the shared task languages, we produced GloVe vectors BIBREF7 from the news, web, and Wikipedia text of the Leipzig Corpora Collection BIBREF8 . We trained 300-dimensional vectors, then reduced them to 100 dimensions with principal component analysis for efficiency.


### Низкое совпадение выбранных доказательств

**bm25, 2ee4ecf98ef7d02c9e4d103968098fe35f067bbb**

In the paper "Controversy in Context": what are the existing datasets for this task?

Ответ: Unanswerable

Answer F1: 0.000; Evidence F1: 0.000.

Один из эталонов: 480 concepts previously analyzed in BIBREF1, BIBREF4

Фрагмент эталонного доказательства: Dataset I consists of 480 concepts previously analyzed in BIBREF1, BIBREF4. 240 are positive examples, titles from the Wikipedia list of controversial issues, and 240 are negative examples chosen at random and exclusive of the positives. Over this dataset, we compare the methodology suggested here to those reported by BIBREF1, BIBREF4. As the latter report overall accuracy of their binary prediction, we convert our controversiality estimates to a binary classification by classifying the higher-scored half as controversial, and the lower half as non-controversial.

**bm25, 1ec0be667a6594eb2e07c50258b120e693e040a8**

In the paper "Polyglot Semantic Role Labeling": what is the monolingual baseline?

Ответ: Unanswerable

Answer F1: 0.000; Evidence F1: 0.000.

Один из эталонов: For each of the shared task languages,  they produced GloVe vectors BIBREF7 from the news, web, and Wikipedia text of the Leipzig Corpora Collection and trained 300-dimensional vectors then reduced them to 100 dimensions with principal component analysis for efficiency.

Фрагмент эталонного доказательства: We use pretrained word embeddings as input to the model. For each of the shared task languages, we produced GloVe vectors BIBREF7 from the news, web, and Wikipedia text of the Leipzig Corpora Collection BIBREF8 . We trained 300-dimensional vectors, then reduced them to 100 dimensions with principal component analysis for efficiency.


### Цитата или идентификатор не прошли проверку

**bm25, 1ec0be667a6594eb2e07c50258b120e693e040a8**

In the paper "Polyglot Semantic Role Labeling": what is the monolingual baseline?

Ответ: Unanswerable

Answer F1: 0.000; Evidence F1: 0.000.

Один из эталонов: For each of the shared task languages,  they produced GloVe vectors BIBREF7 from the news, web, and Wikipedia text of the Leipzig Corpora Collection and trained 300-dimensional vectors then reduced them to 100 dimensions with principal component analysis for efficiency.

Фрагмент эталонного доказательства: We use pretrained word embeddings as input to the model. For each of the shared task languages, we produced GloVe vectors BIBREF7 from the news, web, and Wikipedia text of the Leipzig Corpora Collection BIBREF8 . We trained 300-dimensional vectors, then reduced them to 100 dimensions with principal component analysis for efficiency.

**bm25, 7d503b3d4d415cf3e91ab08bd5a1a2474dd1047b**

In the paper "Subword ELMo": How long is the vocabulary of subwords?

Ответ: Unanswerable

Answer F1: 0.000; Evidence F1: 0.000.

Один из эталонов: 500

Фрагмент эталонного доказательства: In this section, we examine the pre-trained language models of ESuLMo in terms of PPL. All the models' training and evaluation are done on One Billion Word dataset BIBREF19 . During training, we strictly follow the same hyper-parameter published by ELMo, including the hidden size, embedding size, and the number of LSTM layers. Meanwhile, we train each model on 4 Nvidia P40 GPUs, which takes about three days for each epoch. Table TABREF5 shows that our pre-trained language models can improve the performance of RNN-based language models by a large margin and our subword-aware language models outperform all previous RNN-based language models, including ELMo, in terms of PPL. During the experime


### Эталонные абзацы не найдены

**bm25, 85e417231a4bbb6691f7a89bd81710525f8fec4c**

In the paper "Spotting Rumors via Novelty Detection": Do they build a dataset of rumors?

Ответ: Unanswerable

Answer F1: 0.000; Evidence F1: 0.000.

Один из эталонов: Yes

Фрагмент эталонного доказательства: trusted resources: We randomly collected 200 news articles about broad topics commonly reported by news wires over our target time period. These range from news about celebrities and disasters to financial and political affairs as seen in table 1 . Since we operate on Chinese social media, we gathered news articles from Xinhua News Agency, the leading news-wire in China. To ensure a fair evaluation, we collected the news articles before judging rumours, not knowing which rumours we would find later on. We also only consider news articles published before the timestamps of the social media messages.

**bm25, 051034cc94f2c02d3041575c53f969b3311c9ea1**

In the paper "Sentence Simplification with Memory-Augmented Neural Networks": which automatic metrics were used in evaluation?

Ответ: Unanswerable

Answer F1: 0.000; Evidence F1: 0.000.

Один из эталонов: BLEU, SARI

Фрагмент эталонного доказательства: The results of the automatic evaluation are displayed in Table TABREF15 . We first discuss the results on Newsela that contains high-quality simplifications composed by professional editors. In terms of BLEU, all neural models achieved much higher scores than Pbmt-R and Hybrid. NseLstm-B scored highest with a BLEU score of 26.31. With regard to SARI, NseLstm-S scored best among neural models (29.58) and came close to the performance of Hybrid (30.00). This indicates that NSE offers an effective means to better encode complex sentences for sentence simplification.


### Низкое лексическое совпадение ответа

**bm25, 6df57a21ca875e63fb39adece6a9ace5bb2b2cfa**

In the paper "Common-Knowledge Concept Recognition for SEVA": How does labeling scheme look like?

Ответ: The labelling scheme for the dataset is constructed by carefully defining a set of concept-labels based on the operational and system concepts described in the Systems Engineer's Virtual Assistant (SEVA) system and the Systems Engineering Handbook. This set of concept-labels is used to train a sequence labelling task to recognize SE concepts.

Answer F1: 0.185; Evidence F1: 0.000.

Один из эталонов: Based on operation and system concepts, the labels are abb, grp, syscon, opcon, seterm, event, org, art, cardinal, loc and mea.

Фрагмент эталонного доказательства: SE concepts are less ambiguous as compared to generic natural language text. A word usually means one concept. For example, the word `system' usually means the same when referring to a `complex system', `system structure', or `management system' in the SE domain. In generic text, the meaning of terms like `evaluation', `requirement', or `analysis' may contextually differ. We would like domain specific phrases such as `system evaluation', `performance requirement', or `system analysis' to be single entities. Based on the operational and system concepts described in BIBREF0, we carefully construct a set of concept-labels for the SE handbook which is shown in the next section.

**bm25, 845bdcd900c0f96b2ae091d086fb1ab8bb1063f0**

In the paper "Mapping Languages and Demographics with Georeferenced Corpora": Which websites were used in the web crawl?

Ответ: web pages from the Common Crawl and social media from Twitter.

Answer F1: 0.421; Evidence F1: 0.667.

Один из эталонов: 81.5 billion web pages covered in Common Crawl dataset

Фрагмент эталонного доказательства: Data comes from two sources of digital texts: web pages from the Common Crawl and social media from Twitter. Starting with the web-crawled data, we can compare this dataset to previous georeferenced web corpora BIBREF12, BIBREF13. The basic pipeline is to process all text within $<p>$ tags, removing boilerplate content, navigation content, and noisy text. We view each web page as a document containing the remaining material. Documents are then deduplicated by site, by time, and by location.

## Ограничения и улучшения

Сравнение проведено на сбалансированном подмножестве, а не на всём QASPER. Модель 3B и ограниченный контекст могут пропускать длинные цепочки доказательств. Точные цитаты подтверждают происхождение текста, но не достаточность вывода. Следующие проверяемые улучшения — reranking, расширение соседних абзацев, отдельный разбор таблиц и проверка утверждений. Для выбора этих улучшений нужен новый dev-эксперимент, без настройки по текущему test.

![Сравнение методов](comparison.png)

![Влияние глубины поиска](k_sensitivity.png)
