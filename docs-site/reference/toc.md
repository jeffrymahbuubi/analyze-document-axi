# toc

List the sections of an indexed document with their pages and labels

## Usage

```text
analyze-document-axi toc [--depth N] [--fields A,B] [--limit N] [--offset N] [--max-tokens N] [-h] job
```

## Arguments and flags

| Flag | Default | Description |
|---|---|---|
| `job` |  | job id or a unique prefix of at least 4 characters |
| `--depth N` |  | keep sections up to level N (all levels when omitted) |
| `--fields A,B` |  | extra columns, any of: parent, anchor, blocks |
| `--limit N` | `200` | sections to list |
| `--offset N` | `0` | sections to skip |
| `--max-tokens N` | `4000` | output budget in tokens, 500-20000 |
| `-h, --help` |  | show this help and exit |

## Examples

```text
analyze-document-axi toc 3f2a9c01
analyze-document-axi toc 3f2a9c01 --depth 1
analyze-document-axi toc 3f2a9c01 --fields parent,blocks --limit 50
```

## Notes

`toc` lists the sections in document order with `id`, `level`, `title`, the physical start `page` and
the printed `label`. It states the source of the tree as `toc_source`:
`bookmarks`, `bookmarks+headings`, `heuristic` or `none`. With `none` it says that 0 sections were
found and suggests `page <job> --page 1`.

`--fields` adds columns: `parent` (the parent section id), `anchor` (`matched` when the section starts at
the block that matches its bookmark title, `page` when it starts at the first block of its page, and
`heading` for a subsection added from a detected heading) and `blocks` (the number of blocks the
section covers, subsections included). An unknown field name is a usage error that lists the valid ones.

```text
$ analyze-document-axi toc fc7b --depth 1 --fields parent,anchor,blocks
job: fc7b2cffdce68b36
file: greenhouse.pdf
toc_source: bookmarks
count: 3 of 3 total
sections[3]{id,level,title,page,label,parent,anchor,blocks}:
  s1,1,1. Introduction,1,i,null,matched,7
  s3,1,2. Results,2,"1",null,matched,7
  s5,1,3. Conclusion,3,"2",null,matched,3
help[2]: Run `analyze-document-axi section fc7b2cffdce68b36 s1` to read that section,...
```

A list that does not fit the budget shows `count: N of M total` and ends with a `help` line that
continues it with `--offset`. See [lookups](../guide/lookups.md).
