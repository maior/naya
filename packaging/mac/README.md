# The Mac app

A window, a sign in the menu bar and buttons around `naya home`. What is seen in the window, and in which words, is decided by `naya home`; this folder draws nothing of it.

```bash
python3 packaging/mac/make.py DIR      # DIR/Naya.app, needs the command line tools of Xcode
python3 -m pytest packaging/mac        # builds it, starts it and presses its buttons
```

- It uses the Naya and the Rust of this computer, as a terminal finds them. `~/Library/Application Support/Naya/settings.json` can name others: `naya` is the path of the command, `env` goes before what the shell sets.
- What the app starts ends with the app, also when it is killed (`--held`). A server that a terminal started is shown and left alone.
- Only the buttons of the app start and end a server. The pages in the window get nothing from the app, and only pages of this computer open.
- `Naya/Driver.swift` is only in the app of the tests (`--test`).
- On another disk, in Documents, on the Desktop or in Downloads the Mac first asks whether Naya may read there, and Naya waits for the answer. An app that is built anew is asked again.
- It is signed for the computer that built it. To hand it to others it needs a developer account of Apple.
