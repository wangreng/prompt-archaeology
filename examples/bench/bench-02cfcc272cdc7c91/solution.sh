#!/bin/sh
set -eu
cd "${PA_BENCH_ROOT:-/app}"
git apply - <<'PA_FINAL_PATCH'
diff --git a/answer.py b/answer.py
index 8b2a1a2..eca386f 100644
--- a/answer.py
+++ b/answer.py
@@ -1,2 +1,2 @@
 def answer():
-    return 0
+    return 42
PA_FINAL_PATCH
