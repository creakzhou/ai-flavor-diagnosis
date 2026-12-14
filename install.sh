#!/usr/bin/env bash
# ai-flavor-diagnosis installer.
#
#   bash install.sh                  # auto-detect: ~/.claude/skills, ~/.workbuddy/skills, ~/.dsh/skills
#   bash install.sh ~/my/skills      # install into a specific skills directory
#   bash install.sh --force ...      # overwrite an existing install
#
# Copies this repository as <skills-dir>/ai-flavor-diagnosis.

set -euo pipefail

NAME="ai-flavor-diagnosis"
SRC="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
FORCE=0
TARGET=""

while [ $# -gt 0 ]; do
  case "$1" in
    --force|-f) FORCE=1; shift ;;
    -h|--help) sed -n '2,9p' "${BASH_SOURCE[0]}" | sed 's/^# \{0,1\}//'; exit 0 ;;
    *) TARGET="$1"; shift ;;
  esac
done

if [ -z "$TARGET" ]; then
  for base in "$HOME/.claude/skills" "$HOME/.workbuddy/skills" "$HOME/.dsh/skills" "$HOME/.codex/skills"; do
    if [ -d "$base" ]; then TARGET="$base"; break; fi
  done
  if [ -z "$TARGET" ]; then
    TARGET="$HOME/.claude/skills"
    echo "未发现已有的 skills 目录，使用默认位置：$TARGET"
  fi
fi

DEST="$TARGET/$NAME"

if [ -e "$DEST" ] && [ "$FORCE" -ne 1 ]; then
  echo "目标已存在：$DEST" >&2
  echo "如果确认要覆盖，重新运行：bash install.sh --force ${TARGET}" >&2
  exit 1
fi

mkdir -p "$TARGET"
rm -rf "$DEST"
cp -R "$SRC" "$DEST"
rm -rf "$DEST/.git" "$DEST/scripts/__pycache__"

# 自检：主文件在不在，脚本能不能跑
for f in SKILL.md scripts/diagnose.py scripts/lint_patterns.py scripts/check_preserved.py; do
  [ -f "$DEST/$f" ] || { echo "安装失败：缺少 $f" >&2; exit 1; }
done

echo "已安装到：$DEST"

if command -v python3 >/dev/null 2>&1; then
  python3 "$DEST/scripts/lint_patterns.py" "$DEST/assets/sample_before.md" --check >/dev/null 2>&1 || true
  echo "Python：$(python3 -V 2>&1)"
  python3 -c "import jieba" 2>/dev/null && echo "jieba：已安装（中文分词更准）" || echo "jieba：未安装（按字符切分，可选 pkg: pip install jieba）"
else
  echo "警告：未找到 python3。SKILL.md 的规则仍可用，但三个脚本跑不了。" >&2
fi

cat <<EOF

下一步：
  1) 让你的 agent 加载这个技能（重启会话，或说“用 ai-flavor-diagnosis 改这段”）
  2) 手动跑脚本时用这个前缀：
     SKILL_DIR="$DEST"
  3) 试试：
     python3 "$DEST/scripts/lint_patterns.py" "$DEST/assets/sample_before.md"
EOF
