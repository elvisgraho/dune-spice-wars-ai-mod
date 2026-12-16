# Log contract

The build declares every AIMOD row it can write, and the reader checks every row against that declaration.
A log mistake now fails the build in seconds. Before, it failed a strict check after a 10-minute match.
Code: `tools/logschema.py`; test: `tools/test_log_schema.py`.

## Why (evidence, 2026-12-15)

- The 20 newest archived logs held 1,169,858 rows, and 617 of them did not parse fully.
  - 616 were `snap` rows whose arrays the game cut off. All of them are in the 2026-10-25 and 10-26 logs. None
    appeared after that.
  - 1 was a `pguard` row whose field `('e', el)` overwrote the event kind `e` (the `check-worm` match at 21:03 exited
    2 on it).
- The same collision happened twice before: `spos` and `strike` logged an entity as `e`. Each time the fix was a
  special case in `aireport.parse_lines`. Nothing stopped the next emitter from doing it again.
- `build_log` stamps `t` and `g` on every row. A field named `t` or `g` would be overwritten silently, and no parser
  would notice.
- The reader checked 16 of the 206 kinds the build emits (`logdata.CONTRACTS`). It never checked the rest.
- The wire format (`Std.string` of a dynamic object, with unquoted strings) broke 0 rows in the recent logs. A new
  format would need a parser migration and would leave 188 archives unreadable, with no measured gain. The format
  stays.

## Rules

1. Every row goes through one declaration point, `logschema.declare`, at build time.
   - Rule rows use `common._log_ev`. The whole row is written or none of it is, so the variant is exact.
   - Hook rows (`inject.wrapper`, `trace_wrapper`, recorded through `inject.put`) set fields one by one inside traps.
     A row can lack a field whose value threw. Their declared fields are the most a row can have (a subset match).
2. `e`, `t` and `g` belong to the writer. A field with one of these names, a repeated field or a kind that is not
   an identifier raises `ValueError` and fails the build, naming the emitting `file.py:line`.
3. A kind can be written from several sites. For example, `dmz` has `act : war` and `act : on`, and `dact` is both a
   hook row and a rule row. Each distinct field set is one variant. Exactness belongs to the variant. A row must fit
   at least one variant.
4. Each declared field has a tag: `str`, `int`, `num`, `bool`, `ent` (the entity describer's object), `list` or
   `any`. The tag comes from the HL register type, so `any` marks a dynamic value, such as an id, a reason code or an
   order type. An enum is `str`: it prints as its constructor's name. `logschema.KEY_TAGS` types a key whose value
   is always the same kind even through a dynamic register: `f`, the faction's kind, is `str`. A value read with
   `FB.get` (a `Reflect.field` path, so a Dyn register) takes the type its path declares when every class on the path
   declares the field and the type is a number, a bool, an enum or a String (`logschema.reg_tag`; an f64 there is
   `num`). A value boxed with `FB.dyn` takes the type of the register it boxed, under the same rule. An entity read that way stays `any`. `null` fits every tag. `aireport` reads every number as a float, so
   `int` accepts integral floats. The game logs f64 values as ints.
5. `inject.apply` returns the schema in the build report. `mod.py` stores it with each installed boot in the state
   file. `mod.cmd log` archives it in the log's `.meta.json` (`installed_boots`). `logarchive.log_schema` returns it
   only when the archive is verified, the installed build matched the tools (the source map's rule) and both boots
   carry the same schema. `logdata.prepare` checks each row against it. An unknown kind, a missing field (exact
   variants), an unexpected field or a wrong tag is a validation error that names the kind and the emitting source.
   In `--strict` it exits 2.
6. Archives without a schema keep the old 16-kind checks. This covers every log before 2026-12-15 and every boot
   installed before this change.

## Checks

- `test_log_schema.py` reuses the shared test build (`Probe.shared()`, so no extra build; 35 s).
  - The number of declarations equals the number of `build_log` Call ops in the built code (517 on 2026-12-15).
  - For every declared variant, it renders a row in the game's format, parses it with `aireport` and validates it.
  - A reserved key, a repeated key, an undeclared kind, a missing field, an extra field, a wrong tag and an
    overwritten kind each fail. A hook row that lacks one field passes.
- Mutations, each caught: renaming pguard's field back to `e` (the build fails with the source line), dropping the
  declaration of the `call` hook row (count mismatch), and making `check` accept everything (5 failures).
- Offline proof: the 21:03 `wormtest` log (52,759 rows), checked against the current build with the wormtest
  config, leaves 1 invalid row. It is the old `pguard` row (kind `60835`). The first try flagged 13,768 rows, all
  integral floats under an `int` tag. That is why `int` accepts them (rule 4). The build must use the match's
  scenario. Without `wormTest`, the 36 `wtest` rows are unknown kinds.
