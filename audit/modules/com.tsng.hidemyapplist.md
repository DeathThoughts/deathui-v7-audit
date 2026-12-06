# Hide My Applist — `com.tsng.hidemyapplist`

| | |
|---|---|
| API | libxposed |
| Scope | `android` (system_server) |
| Hooks | PackageManagerService query filtering (`icu.nullptr.hidemyapplist.xposed.*`); none in the launcher or SystemUI |

It filters package queries per caller, using a config held in system_server. There is no graphics code and no View code. The filter's caller cache is bounded by the number of installed apps.

**Memory verdict: safe; no launcher or SystemUI impact.**
