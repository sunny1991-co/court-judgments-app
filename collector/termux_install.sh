#!/data/data/com.termux/files/usr/bin/bash
# Kanoon Khoj collector: one-time setup on the phone (Termux). Safe to run again.
set -e
cd "$(dirname "$0")/.."
REPO_DIR="$(pwd)"
echo "== Kanoon Khoj collector setup"
command -v python >/dev/null || pkg install -y python
command -v termux-job-scheduler >/dev/null || pkg install -y termux-api
mkdir -p ~/.config/kanoon && chmod 700 ~/.config/kanoon
if [ ! -s ~/.config/kanoon/token ]; then
  echo "GitHub token paste karo (screen par nahi dikhega), phir Enter:"
  read -rs TOK; echo
  printf '%s' "$TOK" > ~/.config/kanoon/token; chmod 600 ~/.config/kanoon/token
fi
# daily job (Android decides the exact time; needs internet). Job id 878702 (swing uses 878701).
JOB="$HOME/.config/kanoon/run.sh"
cat > "$JOB" <<RUN
#!/data/data/com.termux/files/usr/bin/bash
cd "$REPO_DIR" && git pull -q --ff-only origin main 2>/dev/null || true
python "$REPO_DIR/collector/kanoon_collect.py" acts >> "\$HOME/.config/kanoon/collector.log" 2>&1
[ "\$(date +%u)" = 7 ] && python "$REPO_DIR/collector/kanoon_collect.py" samples >> "\$HOME/.config/kanoon/collector.log" 2>&1 || true
RUN
chmod 700 "$JOB"
termux-job-scheduler --job-id 878702 --script "$JOB" --period-ms 86400000 --persisted true --network any --battery-not-low true \
  && echo "Roz chalne wala kaam laga diya (Termux:API app chahiye)." || echo "Roz wala kaam nahi laga: Termux:API app install karo, phir ye script dobara chalao."
echo "== Abhi ek baar chala rahe hain (pehle sample pages, phir adhiniyam ki list — 10-30 minute)…"
python "$REPO_DIR/collector/kanoon_collect.py" samples
python "$REPO_DIR/collector/kanoon_collect.py" acts
