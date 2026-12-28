# Docker, domyślna sieć mostkowa
docker run -d --name mysql-docker \
  --cpuset-cpus=4-7 --memory=6g --memory-swap=6g \
  -p 3307:3306 \
  -v /srv/bench/docker/data:/var/lib/mysql \
  -v /home/acer/thesis-bench/bench.cnf:/etc/mysql/mysql.conf.d/zz-bench.cnf:ro \
  mysql-bench:8.4.13 mysqld --user=mysql --bind-address=0.0.0.0

# Docker, sieć hosta
docker run -d --name mysql-docker-hostnet \
  --network host \
  --cpuset-cpus=4-7 --memory=6g --memory-swap=6g \
  -v /srv/bench/docker/data:/var/lib/mysql \
  -v /home/acer/thesis-bench/bench.cnf:/etc/mysql/mysql.conf.d/zz-bench.cnf:ro \
  mysql-bench:8.4.13 mysqld --user=mysql --bind-address=127.0.0.1