# kotlinx.serialization keeps its serializers in companion objects.
-keepattributes *Annotation*, InnerClasses
-dontnote kotlinx.serialization.**
-keepclassmembers class com.insomniakd.inkyframe.** {
    *** Companion;
}
-keepclasseswithmembers class com.insomniakd.inkyframe.** {
    kotlinx.serialization.KSerializer serializer(...);
}
