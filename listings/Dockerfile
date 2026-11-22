FROM ubuntu:26.04
ENV DEBIAN_FRONTEND=noninteractive
RUN apt-get update && \
    apt-get install -y --no-install-recommends mysql-server=8.4.13-0ubuntu0.26.04.2 && \
    rm -rf /var/lib/apt/lists/* && \
    mkdir -p /var/run/mysqld && chown mysql:mysql /var/run/mysqld
EXPOSE 3306
