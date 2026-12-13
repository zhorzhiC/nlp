# Gson uses reflection for Retrofit DTO serialization.
-keepattributes Signature
-keepattributes RuntimeVisibleAnnotations,RuntimeVisibleParameterAnnotations,AnnotationDefault
-keep class com.aicar.master.data.** { *; }
# Local scan reports are persisted with Gson and must survive release shrinking.
-keep class com.aicar.master.obd.ScanReport { *; }
-keep class com.aicar.master.obd.ModeResult { *; }
-keep class com.aicar.master.obd.TroubleCode { *; }
-keep class com.aicar.master.obd.Readiness { *; }
-keep class com.aicar.master.obd.Monitor { *; }
-keep class com.aicar.master.obd.FreezeFrame { *; }
-keep class com.aicar.master.obd.Sample { *; }
-keep enum com.aicar.master.obd.ResultStatus { *; }

-keep class com.aicar.master.obd.GarageVehicle { *; }
