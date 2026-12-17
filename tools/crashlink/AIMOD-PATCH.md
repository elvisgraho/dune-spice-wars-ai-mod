# ai-mod patch to crashlink 0.0.9

Vendored copy of pip `crashlink==0.0.9` (MIT, see LICENSE). `tools/` is first on `sys.path` for every script and
test, so `import crashlink` resolves here; the pip copy stays installed only because `mod.py` reads its version
from the package metadata.

Bug: `decomp/function.py` never finished `logic.ai.$AIMilitary.getSiegeableVillages` (f8416, 727 ops) and grew
memory without bound (two runs reached 16 GB and 15 GB). In a loop body, a short-circuit chain
(`if (a && b && c) tail; else continue;`) made `_lift_block` treat the loop header as a bypass of the merge point,
so the merge fell back to the loop boundary and each link lifted the next link's tail in both arms. The tail doubled
per link, and every `_lift_cache` hit cloned the already doubled block: exponential IR.

Fix (all marked `# ai-mod:` in `decomp/function.py`):
- `_find_convergence_node` ranks the common nodes of the arms and takes the nearest one that `_is_clean_merge`
  accepts: no arm may reach, without passing the merge, anything the merge reaches or the enclosing `stop_at`
  (arms that return, throw, break or continue simply end). The same check guards Trap and Switch; a Switch with
  no clean merge falls back to its immediate post-dominator.
- The conditional's "merge at `stop_at` when `stop_at` is bypassed" override ignores a loop header as `stop_at`,
  because reaching the header is a `continue` that lifts nothing.

Result: f8416 decompiles in about 2 s; the tail is emitted once (f8424 lost a duplicated `healingStructures` tail).

Trimmed: `gui/` and `dehlc/` are removed (the crashlink CLI's GUI and native-image lifter need optional packages such
as capstone; nothing here uses them, and `unittest discover -s tools` imported them and failed). `__main__.py` still
names them; the crashlink CLI is not used.
