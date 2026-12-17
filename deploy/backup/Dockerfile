# Резервное копирование (REQ-NF-05): pg_dump + rclone (S3 → папка), busybox crond.
FROM postgres:16-alpine
RUN apk add --no-cache rclone bash
COPY --chmod=755 backup.sh restore.sh /usr/local/bin/
COPY crontab /etc/crontabs/root
ENV TZ=Europe/Moscow
CMD ["crond", "-f", "-l", "8"]
