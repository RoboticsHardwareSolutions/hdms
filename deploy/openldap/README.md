# OpenLDAP (osixia/openldap 2.6.x)

Свой LDAP-сервер HDMS (решение Q11/Q13): пользователи и группы ролей. Backend читает его через
`ldap3` (MVP-1), соответствие «группа → роль» хранится в таблице `ldap_group_role`.

## Как это устроено

- Образ `osixia/openldap:2.6.15` — мажор v2: работает не от root, слушает **3890/6360**, пароли принимает
  только хешами (`*_PASSWORD_HASHED`), bootstrap выполняется один раз при пустых volume.
- Дерево: `dc=hdms,dc=local` → `ou=users`, `ou=groups`, `ou=services` (создаёт `OPENLDAP_BOOTSTRAP_DATA_TREE=true`).
- Overlay `memberof` включён. Нюанс: при bootstrap через `slapadd` атрибут `memberOf` у пользователей
  не заполняется (проверено на 2.6.15) — он появляется для групп, добавленных позже через `ldapmodify`.
  Роли надёжнее брать поиском групп по `member=uid=…` (это и делает backend в MVP-1).
- Начальные данные — LDIF в каталоге `.../ldif/data/custom` (только при первом старте):
  - dev: `openldap/ldif/` — группы ролей и тестовые пользователи `reader1`, `engineer1`, `approver1`, `admin1`
    (пароль = uid);
  - prod: `openldap/ldif-prod/` — группы ролей и первый админ `admin1` с паролем из `.env`
    (`LDAP_BOOTSTRAP_ADMIN_PASSWORD_HASHED`, подставляется в `80-admin.ldif.template`).
- Dev: plain `ldap://localhost:1389`. Prod: plain внутри compose-сети, LDAPS только на `127.0.0.1:1636`
  хоста; StartTLS включается вместе с HTTPS (`OPENLDAP_BOOTSTRAP_TLS=true`, сертификаты в
  `/container/services/openldap/assets/certs/{tls.crt,tls.key,ca.crt}`).

## Пароли и хеши

Пароль администратора каталога (`cn=admin,dc=hdms,dc=local`) задан в `.env` дважды: открытым — для bind
из backend (`LDAP_ADMIN_PASSWORD`) и хешем — для slapd (`LDAP_ADMIN_PASSWORD_HASHED`). Хеш:

```sh
# на Mac
slappasswd -h '{SSHA}' -s 'пароль'
# или образом (prod)
docker run --rm osixia/openldap:2.6.15 run -- openldap-ctl password hash 'пароль'
```

## Проверка

```sh
ldapwhoami -x -H ldap://localhost:1389 -D uid=engineer1,ou=users,dc=hdms,dc=local -w engineer1
ldapsearch -x -H ldap://localhost:1389 -D cn=admin,dc=hdms,dc=local -w admin \
  -b ou=groups,dc=hdms,dc=local '(cn=hdms-*)' member
```

## Завести пользователя (prod)

```sh
cat > /tmp/user.ldif <<'EOF'
dn: uid=ivanov,ou=users,dc=hdms,dc=local
objectClass: inetOrgPerson
cn: Ivan Ivanov
sn: Ivanov
uid: ivanov
mail: ivanov@example.com
userPassword: {SSHA}...
EOF
docker compose -f deploy/compose.prod.yml --env-file .env exec openldap \
  ldapadd -x -H ldap://localhost:3890 -D cn=admin,dc=hdms,dc=local -w "$LDAP_ADMIN_PASSWORD" -f /tmp/user.ldif
# добавить в группу инженеров
docker compose -f deploy/compose.prod.yml --env-file .env exec openldap \
  ldapmodify -x -H ldap://localhost:3890 -D cn=admin,dc=hdms,dc=local -w "$LDAP_ADMIN_PASSWORD" <<'EOF'
dn: cn=hdms-engineer,ou=groups,dc=hdms,dc=local
changetype: modify
add: member
member: uid=ivanov,ou=users,dc=hdms,dc=local
EOF
```

LDIF-файлы bootstrap должны быть в LF (`.gitattributes`), записи — без `changetype` (bootstrap идёт через `slapadd`).

## Бэкап

`openldap-ctl backup <имя>` внутри контейнера пишет LDIF-выгрузку в `/var/lib/openldap/openldap-backups`
(volume `ldap_backups`). В регулярный бэкап не входит — выполнять перед изменениями каталога:
`docker compose … exec openldap openldap-ctl backup before-change-$(date +%F)`.
