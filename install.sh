#!/usr/bin/env bash
# orkestr o'rnatuvchisi (macOS/Linux). Hech qanday sudo kerak emas.
set -e
SRC="$(cd "$(dirname "$0")" && pwd)"
DIR="$HOME/.orkestr"
BIN="$HOME/.local/bin"

if ! command -v python3 >/dev/null 2>&1; then
  echo "Python 3 topilmadi. Terminalda 'python3 --version' deb yozing, macOS o'rnatishni taklif qiladi."
  exit 1
fi

mkdir -p "$DIR" "$BIN"
cp "$SRC/orkestr.py" "$DIR/orkestr.py"
chmod +x "$DIR/orkestr.py"
ln -sf "$DIR/orkestr.py" "$BIN/orkestr"
echo "✓ o'rnatildi: $BIN/orkestr"

case ":$PATH:" in
  *":$BIN:"*) ;;
  *)
    if [ -f "$HOME/.zshrc" ] && grep -q '.local/bin' "$HOME/.zshrc"; then :; else
      echo 'export PATH="$HOME/.local/bin:$PATH"' >> "$HOME/.zshrc"
      echo "• PATH ~/.zshrc ga qo'shildi. YANGI terminal oynasini oching."
    fi
    ;;
esac

python3 "$DIR/orkestr.py" init
