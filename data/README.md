Older versions saved each writer's post metadata here as `<writer>.json`. It now lives in `data/<writer>.json` inside
the folder given with `--directory`. A file here is read once, the next time you scrape or update that writer, and
copied into that folder. Only posts whose markdown is in that folder are copied. The file here is not changed.
