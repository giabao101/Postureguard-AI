#!/usr/bin/env bash
# Cài DeepTutor + Caddy trên máy chủ Ubuntu (Oracle Cloud Always Free, ARM hoặc x86).
# Chạy lại được nhiều lần: giữ khoá và dữ liệu cũ, chỉ hỏi lại mật khẩu khi chưa có.
#   bash setup.sh                 # tên miền tự đặt theo IP: <ip>.sslip.io (HTTPS miễn phí)
#   DT_DOMAIN=gia-su.example.com bash setup.sh   # nếu bạn có tên miền riêng trỏ về IP máy
set -euo pipefail
cd "$(dirname "$0")"

say() { printf '\n\033[1;36m▶ %s\033[0m\n' "$*"; }

# ── 1. Docker ──────────────────────────────────────────────────────────────────
if ! command -v docker >/dev/null 2>&1; then
  say "Cài Docker (script chính thức get.docker.com)"
  curl -fsSL https://get.docker.com | sudo sh
fi
DOCKER="sudo docker"

# ── 2. Mở cổng 80/443 trong tường lửa của máy (ảnh Ubuntu của Oracle chặn sẵn, chỉ mở cổng 22) ──
say "Mở cổng 80, 443 trong iptables"
for p in 80 443; do
  sudo iptables -C INPUT -p tcp --dport "$p" -j ACCEPT 2>/dev/null \
    || sudo iptables -I INPUT 1 -p tcp --dport "$p" -j ACCEPT
done
if command -v netfilter-persistent >/dev/null 2>&1; then
  sudo netfilter-persistent save >/dev/null
else
  sudo mkdir -p /etc/iptables && sudo sh -c 'iptables-save > /etc/iptables/rules.v4'
fi

# ── 3. Tên miền HTTPS ────────────────────────────────────────────────────────────
IP="$(curl -fsS https://api.ipify.org || true)"
if [ -z "${DT_DOMAIN:-}" ]; then
  [ -n "$IP" ] || { echo "Không lấy được IP công khai — đặt DT_DOMAIN rồi chạy lại."; exit 1; }
  DT_DOMAIN="$(echo "$IP" | tr . -).sslip.io"
fi
say "Tên miền: $DT_DOMAIN"

# ── 4. Khoá cho PostureGuard + tài khoản đăng nhập giao diện ─────────────────────
umask 077
[ -s .pg_key ] || openssl rand -hex 24 > .pg_key
PG_KEY="$(cat .pg_key)"

if [ ! -s .basic_auth ]; then
  read -r -p "Tên đăng nhập giao diện DeepTutor [hocsinh]: " DT_USER
  DT_USER="${DT_USER:-hocsinh}"
  while true; do
    read -r -s -p "Mật khẩu (≥ 10 ký tự): " P1; echo
    read -r -s -p "Nhập lại mật khẩu: " P2; echo
    [ "$P1" = "$P2" ] && [ "${#P1}" -ge 10 ] && break
    echo "Mật khẩu không khớp hoặc quá ngắn, nhập lại."
  done
  HASH="$($DOCKER run --rm caddy:2 caddy hash-password --plaintext "$P1")"
  unset P1 P2
  printf '%s %s\n' "$DT_USER" "$HASH" > .basic_auth
fi
read -r DT_USER HASH < .basic_auth

# ── 5. Caddyfile ────────────────────────────────────────────────────────────────
say "Ghi Caddyfile"
render_caddyfile() {   # $1 = địa chỉ site, $2 = backend, $3 = giao diện
cat <<EOF
$1 {
	encode zstd gzip

	# Kênh riêng cho PostureGuard trên Render: chỉ mở khi header khoá đúng
	@pg_ok {
		path /pg/ws
		header X-PostureGuard-Key $PG_KEY
	}

	# route giữ ĐÚNG thứ tự viết: khoá đúng → backend; /pg khác → chặn; còn lại → đăng nhập + giao diện
	route {
		handle @pg_ok {
			uri strip_prefix /pg
			reverse_proxy $2
		}
		handle /pg/* {
			respond "Forbidden" 403
		}
		handle {
			basic_auth {
				$DT_USER $HASH
			}
			reverse_proxy $3
		}
	}
}
EOF
}
render_caddyfile "$DT_DOMAIN" deeptutor:8001 deeptutor:3782 > Caddyfile
chmod 600 Caddyfile

# ── 6. Chạy ─────────────────────────────────────────────────────────────────────
say "Tải image và khởi động (lần đầu mất vài phút)"
$DOCKER compose pull
$DOCKER compose up -d

say "Chờ DeepTutor sẵn sàng…"
for i in $(seq 1 60); do
  if $DOCKER exec deeptutor python /app/healthcheck.py >/dev/null 2>&1; then echo "DeepTutor đã chạy."; break; fi
  sleep 5
done

cat <<EOF

════════════════════════════════════════════════════════════════════
 XONG. Giao diện DeepTutor:  https://$DT_DOMAIN
       Đăng nhập:            $DT_USER / (mật khẩu bạn vừa đặt)

 Điền vào Render → Environment (rồi Save, Render tự khởi động lại):
   DEEPTUTOR_URL      = https://$DT_DOMAIN/pg
   DEEPTUTOR_KEY      = $PG_KEY
   DEEPTUTOR_WEB_URL  = https://$DT_DOMAIN

 Khoá nằm trong file .pg_key — KHÔNG chia sẻ, KHÔNG commit lên GitHub.
════════════════════════════════════════════════════════════════════
EOF
