# Desktop preview (simulation)

A look at the planned workspace, using the sample tasks in `fixtures/workspace.json`.
Nothing runs. It has no connection to the queue, a model, the network or saved sessions,
and closing it discards anything you typed. Do not present it as the working app.

To open it, double-click `index.html`. It is one file, so you can copy it anywhere.

- **Search:** type a word, then press Tab to reach a matching task. Clear the field to see all tasks.
- **Tasks:** click a task, or use the arrow keys, Home and End.
- **Sidequest:** select part of an answer and choose **Start Sidequest from selection**. With the
  keyboard, choose **Start a Sidequest** and pick a passage from the list.
- **Narrow windows:** tasks and details become separate views. Enter opens a task and Escape goes back.

If you change `fixtures/workspace.json`, copy it into the `workspace` block in `index.html`.
This test fails if they differ:

```text
python -B -m unittest preview/test_preview.py
```
