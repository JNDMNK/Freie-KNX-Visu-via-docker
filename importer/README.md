# knx-project-export

A separate program under GPL-2.0-only. It reads an ETS project (`.knxproj`) with
[xknxproject](https://github.com/XKNX/xknxproject) and prints a simple JSON document.

```sh
echo -n "password or nothing" | .venv/bin/python -I knx_project_export.py project.knxproj
```

KNX-Visu starts it as its own process and reads the JSON. The two programs share no code, and KNX-Visu must
never import anything from this folder.

| Exit code | Meaning |
| --- | --- |
| 0 | JSON on standard output |
| 3 | A password is needed or the given one is wrong |
| 4 | Not a readable ETS project |
| 5 | The project needs too much memory or time |
