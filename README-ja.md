# claude-code-sixel-hook

[English](README.md) | 日本語

[Claude Code](https://docs.claude.com/en/docs/claude-code/overview) の
[PostToolUse フック](https://docs.claude.com/en/docs/claude-code/hooks)で、
ツール応答に含まれる画像を [libsixel](https://github.com/saitoha/libsixel)
経由でターミナルに自動表示する仕組み。[MCP](https://modelcontextprotocol.io)
サーバが返した画像も、`Read` ツールで読んだ画像ファイルも、専用の MCP を
書くことなく見えるようになります。

画像が来ると [tmux](https://github.com/tmux/tmux/wiki) の右側に一時ペインを
開いて [sixel](https://en.wikipedia.org/wiki/Sixel) で描画します。次の画像が
来ると古いペインを閉じて新しいペインに差し替え。任意のキーで閉じます。

![スクリーンショット: 左に Claude Code、右ペインに sixel で画像プレビュー](screenshot.png)

## 前提

- `img2sixel` ([libsixel](https://github.com/saitoha/libsixel))
- [tmux](https://github.com/tmux/tmux/wiki) 3.4 以上（ネイティブ sixel 対応）
- sixel 対応の外側ターミナル
  - 動作確認: [Konsole](https://konsole.kde.org/)
  - 他にも [mlterm](https://mlterm.sourceforge.net/),
    [WezTerm](https://wezfurlong.org/wezterm/),
    [foot](https://codeberg.org/dnkl/foot),
    [xterm](https://invisible-island.net/xterm/) (sixel ビルド) など
- Python 3.10 以上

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

## インストール

1. このリポジトリを任意のパスにクローン。
2. `sixel_hook.py` を実行可能にする（既に +x ですが念のため）。

   ```sh
   chmod +x sixel_hook.py
   ```

3. Claude Code の
   [`~/.claude/settings.json`](https://docs.claude.com/en/docs/claude-code/settings)
   に [PostToolUse フック](https://docs.claude.com/en/docs/claude-code/hooks)を
   追加。`command` のパスは自分のクローン先に合わせて書き換えてください。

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

   matcher の意味:
   - `mcp__.*` — すべての MCP ツール呼び出し（画像返す可能性のあるものを広くカバー）
   - `Read` — Claude Code の Read ツールで画像ファイルを読んだとき

4. tmux で sixel 機能を有効化。`~/.tmux.conf` に追記:

   ```tmux
   set -as terminal-features ",*:sixel"
   ```

   既存の tmux セッションで即時反映したい場合:

   ```sh
   tmux source-file ~/.tmux.conf
   ```

5. Claude Code を再起動して settings.json のフック登録を反映。

## 動作確認

Claude Code 上で画像ファイルを Read するか、画像を返す MCP ツールを呼ぶと、
tmux の右側に画像ペインが開きます。

## 対応している画像形状

`tool_response` JSON を再帰的に走査して、以下の3形状から base64 を抽出します:

| 形状 | 出どころ |
|---|---|
| `{"type":"image","data":"<b64>","mimeType":"<mime>"}` | [MCP の `ImageContent`](https://modelcontextprotocol.io/specification/2025-06-18/server/tools#image-content) 標準形 |
| `{"type":"image","file":{"base64":"<b64>","type":"<mime>"}}` | Claude Code の `Read` ツール |
| `{"type":"image","source":{"type":"base64","media_type":"<mime>","data":"<b64>"}}` | [Anthropic API のイメージブロック](https://docs.claude.com/en/docs/build-with-claude/vision)形 |

## 仕組み

```
MCP/Read ─→ Claude Code が応答受信
              ├─→ 画像をモデルへ (Claude が見る)
              └─→ PostToolUse hook (sixel_hook.py)
                     ├─ stdin: tool_response JSON
                     ├─ find_images で base64 抽出
                     ├─ img2sixel で sixel 変換
                     └─ tmux split-window で右ペイン描画
```

同じバイト列が二経路に分岐するだけなので、Claude が見ている画像と
ユーザーが sixel で見ている画像は同一です（img2sixel の減色ロスだけ違う）。

## トラブルシュート

- **ペインは開くが画像にならない（テキスト化け）**:
  外側ターミナルが sixel 非対応か、`tmux set -as terminal-features ",*:sixel"`
  が効いていない。`tmux show -gs terminal-features` で確認。
- **画像が小さい/大きい**:
  `sixel_hook.py` の `MAX_WIDTH` を変更（既定 800px）。

## 既知の制限

- tmux 内専用設計。tmux 外では `/dev/tty` に直書きしますが、Claude Code の
  TUI 再描画で被るのでまともに見えません。
- 同一フック呼び出しで複数画像が来た場合、最後の1枚だけが残ります
  （順次 kill+create で上書きするため）。
- tmux popup には sixel を流せませんでした（tmux 3.6 で確認）。なので
  `split-window` 方式を採用しています。
