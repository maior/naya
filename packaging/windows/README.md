# The Windows app

A window, a sign beside the clock and buttons around `naya home`. What is seen in the window, and in which words, is decided by `naya home`; this folder draws nothing of it.

```bat
python packaging\windows\make.py DIR      :: DIR\Naya, start Naya.exe there
python -m pytest packaging\windows        :: builds it, starts it and presses its buttons
```

- It is built with the C# compiler that Windows has. One part is fetched from nuget.org: `Microsoft.Web.WebView2`, Microsoft's own, which puts a web page into a window. `make.py` names its version and its fingerprint and takes no other file. Its licence is copied along. The part is not kept in this repository.
- The pages are drawn by the WebView2 Runtime, which Windows 11 brings along. Where it is missing the window says so.
- It uses the Naya and the Rust of this computer, as a terminal finds them. `%LOCALAPPDATA%\Naya\settings.json` can name others: `naya` is the path of the command, `env` goes before what Windows sets.
- What the app starts ends with the app. When it is quit, the servers first give the answers that they are making; when it is killed, Windows ends them at once, for all of them are in one job. A server that a terminal started is shown and left alone.
- Closing the window leaves the sign beside the clock, and the watching goes on. Quit is in the menu of that sign.
- Only the buttons of the app start and end a server. The pages in the window get nothing from the app, and only pages of this computer open.
- `Naya/Driver.cs` is only in the app of the tests (`--test`).
- It is not signed, for it is an example that you build yourself. Windows may warn on another computer that gets the finished file.
