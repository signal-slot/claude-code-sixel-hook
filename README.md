# claude-code-sixel-hook

English | [日本語](README-ja.md)

A [Claude Code](https://docs.claude.com/en/docs/claude-code/overview)
[PostToolUse hook](https://docs.claude.com/en/docs/claude-code/hooks) that
auto-renders images from tool responses in your terminal via
[libsixel](https://github.com/saitoha/libsixel). Images returned by
[MCP](https://modelcontextprotocol.io) servers and image files opened with
the `Read` tool both show up without needing a dedicated MCP server.

When an image arrives, a temporary [tmux](https://github.com/tmux/tmux/wiki)
pane opens on the right and draws it as
[sixel](https://en.wikipedia.org/wiki/Sixel). The next image kills the
previous pane and replaces it. Dismiss with any key.

![Screenshot: Claude Code on the left, sixel image preview pane on the right](screenshot.png)

## Requirements

- `img2sixel` ([libsixel](https://github.com/saitoha/libsixel))
- [tmux](https://github.com/tmux/tmux/wiki) 3.4+ (native sixel support)
- A sixel-capable outer terminal
  - Verified: [Konsole](https://konsole.kde.org/)
  - Also: [mlterm](https://mlterm.sourceforge.net/),
    [WezTerm](https://wezfurlong.org/wezterm/),
    [foot](https://codeberg.org/dnkl/foot),
    [xterm](https://invisible-island.net/xterm/) (sixel build), etc.
- Python 3.10+

```sh
# Gentoo
sudo emerge media-gfx/libsixel
# Debian / Ubuntu
sudo apt install libsixel-bin
# Arch
sudo pacman -S libsixel
# Fedora
sudo dnf install libsixel
# Homebrew
brew install libsixel
```

## Install

1. Clone this repository to a path of your choice.
2. Make sure `sixel_hook.py` is executable (it ships with +x, but just in
   case):

   ```sh
   chmod +x sixel_hook.py
   ```

3. Add a [PostToolUse hook](https://docs.claude.com/en/docs/claude-code/hooks)
   in Claude Code's
   [`~/.claude/settings.json`](https://docs.claude.com/en/docs/claude-code/settings).
   Replace the `command` path with where you cloned the repo.

   ```json
   {
     "hooks": {
       "PostToolUse": [
         {
           "matcher": "mcp__.*|Read",
           "hooks": [
             {
               "type": "command",
               "command": "/absolute/path/to/claude-code-sixel-hook/sixel_hook.py"
             }
           ]
         }
       ]
     }
   }
   ```

   Matcher meaning:
   - `mcp__.*` — every MCP tool call (broad coverage of anything that may
     return images)
   - `Read` — Claude Code's Read tool reading an image file

4. Enable sixel passthrough in tmux. Add to `~/.tmux.conf`:

   ```tmux
   set -as terminal-features ",*:sixel"
   ```

   To apply it to a running tmux session immediately:

   ```sh
   tmux source-file ~/.tmux.conf
   ```

5. Restart Claude Code so the new hook registration takes effect.

## Try it

In Claude Code, either Read an image file or call an MCP tool that returns
an image — a preview pane will open on the right side of tmux.

## Supported image shapes

The hook walks `tool_response` JSON recursively and extracts base64 from
the three shapes below:

| Shape | Origin |
|---|---|
| `{"type":"image","data":"<b64>","mimeType":"<mime>"}` | [MCP `ImageContent`](https://modelcontextprotocol.io/specification/2025-06-18/server/tools#image-content) standard |
| `{"type":"image","file":{"base64":"<b64>","type":"<mime>"}}` | Claude Code's `Read` tool |
| `{"type":"image","source":{"type":"base64","media_type":"<mime>","data":"<b64>"}}` | [Anthropic API image block](https://docs.claude.com/en/docs/build-with-claude/vision) |

## How it works

```
MCP/Read ─→ Claude Code receives the response
              ├─→ image is handed to the model (Claude sees it)
              └─→ PostToolUse hook (sixel_hook.py)
                     ├─ stdin: tool_response JSON
                     ├─ find_images extracts base64
                     ├─ img2sixel converts to sixel
                     └─ tmux split-window draws it in the right pane
```

The same bytes branch into two paths, so the image Claude sees and the one
you see as sixel are identical — the only difference is color quantization
loss from `img2sixel`.

## Troubleshooting

- **Pane opens but the image renders as garbage text**:
  Either the outer terminal doesn't support sixel, or
  `tmux set -as terminal-features ",*:sixel"` is not in effect. Check with
  `tmux show -gs terminal-features`.
- **Image is too small or too large**:
  Adjust `MAX_WIDTH` in `sixel_hook.py` (default 800 px).

## Known limitations

- Designed for tmux. Outside tmux it writes raw sixel to `/dev/tty`, but
  Claude Code's TUI usually overdraws it so it's barely visible.
- If a single hook invocation receives multiple images, only the last one
  survives (the pane is killed and recreated for each image).
- `tmux display-popup` cannot render sixel (verified on tmux 3.6), so the
  hook uses `split-window` instead.
