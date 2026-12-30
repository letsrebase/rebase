# A shell inside the private network: psql 18, sshd for `az webapp ssh`, and the two
# commands a person needs there. It serves no page.
FROM alpine:3.23

RUN apk add --no-cache bash busybox-extras ca-certificates curl jq openssh-server postgresql18-client \
 && ssh-keygen -A \
 # App Service opens the session as root with this fixed password, after the caller has
 # signed in to Azure. Port 2222 is not reachable from anywhere else.
 && echo 'root:Docker!' | chpasswd \
 && mkdir -p /var/www

COPY sshd_config /etc/ssh/sshd_config
COPY bin/ /usr/local/bin/
RUN chmod 0755 /usr/local/bin/*

EXPOSE 8080 2222
CMD ["ops-entrypoint"]
