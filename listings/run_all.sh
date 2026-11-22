#!/bin/bash
DB=${DB:-sbtest}
TABLE_SIZE=${TABLE_SIZE:-1000000}
WORKLOAD=${WORKLOAD:-oltp_read_write}
ROUNDS=${ROUNDS:-5}
WARMUP=${WARMUP:-30}
RUNTIME=${RUNTIME:-60}
VARIANTS="host docker dockernet lxc kvm"
OUT=$HOME/thesis-bench/results/$DB-$WORKLOAD-${RAND:-special}-$(date +%Y%m%d-%H%M%S)
mkdir -p "$OUT"
CSV=$OUT/results.csv
echo "variant,round,tps,qps,p95_ms,avg_ms,temp_c" > "$CSV"
ADDR=127.0.0.1
PORT=3306

sudo -v
( while true; do sudo -n true; sleep 50; kill -0 $$ 2>/dev/null || exit; done ) &
KEEP=$!

# machine state 
echo performance | sudo tee /sys/devices/system/cpu/cpu*/cpufreq/scaling_governor >/dev/null
for c in 4 5 6 7 8 9 10 11; do
  echo 2000000 | sudo tee /sys/devices/system/cpu/cpu$c/cpufreq/scaling_min_freq \
    /sys/devices/system/cpu/cpu$c/cpufreq/scaling_max_freq >/dev/null
done
sudo swapoff -a
sudo grep -q 'lxc.signal.halt' /var/lib/lxc/mysql-lxc/config || \
  echo 'lxc.signal.halt = SIGTERM' | sudo tee -a /var/lib/lxc/mysql-lxc/config >/dev/null

# helpers
wait_ready() {
  for i in $(seq 1 90); do
    mysql -h "$ADDR" -P "$PORT" -usbtest -psbtest -e "SELECT 1" >/dev/null 2>&1 && return 0
    sleep 2
  done
  echo "!! $1 did not become ready" >&2
  return 1
}

start_variant() {
  case $1 in
    host)
      mountpoint -q /var/lib/mysql || sudo mount --bind /srv/bench/host/data /var/lib/mysql
      sudo systemctl start mysql; ADDR=127.0.0.1; PORT=3306 ;;
    docker)
      sudo docker start mysql-docker >/dev/null; ADDR=127.0.0.1; PORT=3307 ;;
    dockernet)
      sudo docker start mysql-docker-hostnet >/dev/null; ADDR=127.0.0.1; PORT=3306 ;;
    lxc)
      sudo lxc-start -n mysql-lxc -d; ADDR=10.0.3.50; PORT=3306 ;;
    kvm)
      sudo virsh start mysql-kvm >/dev/null
      for i in 0 1 2 3; do sudo virsh vcpupin mysql-kvm $i $((i+4)) >/dev/null; done
      sudo virsh emulatorpin mysql-kvm 4-7 >/dev/null
      PORT=3306; ADDR=""
      for i in $(seq 1 60); do
        ADDR=$(sudo virsh domifaddr mysql-kvm | awk '/ipv4/ {print $4}' | cut -d/ -f1)
        [ -n "$ADDR" ] && break
        sleep 2
      done ;;
  esac
  wait_ready "$1"
}

stop_variant() {
  case $1 in
    host)      sudo systemctl stop mysql ;;
    docker)    sudo docker stop -t 60 mysql-docker >/dev/null ;;
    dockernet) sudo docker stop -t 60 mysql-docker-hostnet >/dev/null ;;
    lxc)       sudo lxc-stop -n mysql-lxc -t 60 ;;
    kvm)
      sudo virsh shutdown mysql-kvm >/dev/null 2>&1
      for i in $(seq 1 90); do
        sudo virsh domstate mysql-kvm 2>/dev/null | grep -q "shut off" && break
        sleep 2
      done ;;
  esac
}

stop_all() { for v in $VARIANTS; do stop_variant $v >/dev/null 2>&1; done; }
trap 'stop_all; kill $KEEP 2>/dev/null' EXIT

SB() {  # $1 = seconds, $2 = sysbench command
  taskset -c 8-11 sysbench $WORKLOAD --mysql-host="$ADDR" --mysql-port="$PORT" \
    --mysql-user=sbtest --mysql-password=sbtest --mysql-db=$DB \
    --tables=8 --table-size=$TABLE_SIZE --rand-type=${RAND:-special} --threads=8 --time="$1" "$2"
}

# start from a clean state, prepare data where missing
stop_all
echo "== preparing data where missing =="
for v in $VARIANTS; do
  start_variant $v || { stop_variant $v; continue; }
  n=$(mysql -h "$ADDR" -P "$PORT" -usbtest -psbtest -N \
      -e "SELECT COUNT(*) FROM information_schema.tables WHERE table_schema='$DB'" 2>/dev/null)
  if [ "${n:-0}" -lt 8 ]; then echo "preparing $v ..."; SB 0 prepare >/dev/null 2>&1; fi
  stop_variant $v
done

# measurements
for r in $(seq 1 $ROUNDS); do
  for v in $(shuf -e $VARIANTS); do
    echo "== round $r: $v =="
    sync; echo 3 | sudo tee /proc/sys/vm/drop_caches >/dev/null
    start_variant $v || { echo "!! skipping $v"; stop_variant $v; continue; }
    SB "$WARMUP" run >/dev/null 2>&1
    f="$OUT/$v-r$r.txt"
    SB "$RUNTIME" run > "$f" 2>&1
    temp=""
    for z in /sys/class/thermal/thermal_zone*; do
      [ "$(cat $z/type 2>/dev/null)" = x86_pkg_temp ] && temp=$(( $(cat $z/temp) / 1000 ))
    done
    tps=$(awk '/transactions:/ {print substr($3,2)}' "$f")
    qps=$(awk '/^ +queries:/ {print substr($3,2)}' "$f")
    p95=$(awk '/95th percentile:/ {print $3}' "$f")
    avg=$(awk '/^ +avg:/ {print $2}' "$f")
    echo "$v,$r,$tps,$qps,$p95,$avg,$temp" | tee -a "$CSV"
    stop_variant $v
    sleep 20
  done
done

# summary
echo
{
  printf "%-10s %5s %9s %8s %8s %6s %8s %9s\n" variant runs tps_mean tps_min tps_max cv_% p95_ms vs_host_%
  awk -F, 'NR>1 {n[$1]++; v[$1,n[$1]]=$3; s[$1]+=$3; p[$1]+=$5}
  END {
    for (k in n) M[k]=s[k]/n[k]
    for (k in n) {
      mn=1e12; mx=0; ss=0
      for (i=1;i<=n[k];i++) { x=v[k,i]; if (x<mn) mn=x; if (x>mx) mx=x; ss+=(x-M[k])^2 }
      sd=(n[k]>1)?sqrt(ss/(n[k]-1)):0
      rel=("host" in M)?100*(M[k]/M["host"]-1):0
      printf "%-10s %5d %9.1f %8.1f %8.1f %6.1f %8.2f %9.1f\n",k,n[k],M[k],mn,mx,100*sd/M[k],p[k]/n[k],rel
    }
  }' "$CSV" | sort
} | tee "$OUT/summary.txt"
echo "Results saved in $OUT"
