#!/usr/bin/env bash
# Добавить пользователя в dev/prod OpenLDAP HDMS и включить в группу роли.
# Переменные: LOGIN (обязателен), FULL_NAME, ROLE (reader|engineer|approver|admin, по умолчанию reader),
# PASSWORD (если пусто — генерируется и печатается один раз), EMAIL (необязательно),
# LDAP_SUFFIX, LDAP_ADMIN_PASSWORD, COMPOSE (строка запуска docker compose, по умолчанию dev).
set -euo pipefail

LOGIN="${LOGIN:?задайте LOGIN}"
FULL_NAME="${FULL_NAME:-$LOGIN}"
ROLE="${ROLE:-reader}"
SUFFIX="${LDAP_SUFFIX:-dc=hdms,dc=local}"
ADMIN_PW="${LDAP_ADMIN_PASSWORD:?задайте LDAP_ADMIN_PASSWORD}"
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
COMPOSE="${COMPOSE:-docker compose -f "$SCRIPT_DIR/../compose.dev.yml" --env-file "$SCRIPT_DIR/../../.env"}"
case "$ROLE" in reader|engineer|approver|admin) ;; *) echo "ROLE должен быть reader|engineer|approver|admin" >&2; exit 2 ;; esac
GENERATED=""
if [[ -z "${PASSWORD:-}" ]]; then
  GENERATED=" (сохраните: повторно не показывается)"
  PASSWORD="$(openssl rand -base64 12)"
fi

if command -v slappasswd >/dev/null 2>&1; then
  HASH="$(slappasswd -h '{SSHA}' -s "$PASSWORD")"
else
  HASH="$(docker run --rm osixia/openldap:2.6.15 run -- openldap-ctl password hash "$PASSWORD")"
fi
USER_DN="uid=$LOGIN,ou=users,$SUFFIX"
GROUP_DN="cn=hdms-$ROLE,ou=groups,$SUFFIX"

$COMPOSE exec -T openldap ldapadd -x -H ldap://localhost:3890 -D "cn=admin,$SUFFIX" -w "$ADMIN_PW" <<LDIF
dn: $USER_DN
objectClass: inetOrgPerson
cn: $FULL_NAME
sn: ${FULL_NAME##* }
uid: $LOGIN
${EMAIL:+mail: $EMAIL}
userPassword: $HASH
LDIF

# в группе мог остаться «висящий» member после удаления пользователя — сначала убираем, затем добавляем
$COMPOSE exec -T openldap ldapmodify -x -H ldap://localhost:3890 -D "cn=admin,$SUFFIX" -w "$ADMIN_PW" <<LDIF || true
dn: $GROUP_DN
changetype: modify
delete: member
member: $USER_DN
LDIF
$COMPOSE exec -T openldap ldapmodify -x -H ldap://localhost:3890 -D "cn=admin,$SUFFIX" -w "$ADMIN_PW" <<LDIF
dn: $GROUP_DN
changetype: modify
add: member
member: $USER_DN
LDIF

echo "Пользователь $LOGIN ($FULL_NAME) добавлен в группу hdms-$ROLE; пароль: $PASSWORD$GENERATED"
echo "Проверка: ldapwhoami -x -H ldap://localhost:1389 -D '$USER_DN' -w '<пароль>'"
