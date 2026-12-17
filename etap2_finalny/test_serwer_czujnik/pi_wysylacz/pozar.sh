#!/bin/sh
PLIK=/tmp/pbl3_pozar
case "$1" in
  start) touch "$PLIK"; echo "Pożar symulowany: START" ;;
  stop)  rm -f "$PLIK"; echo "Pożar symulowany: STOP" ;;
  *)     echo "użycie: sh pozar.sh start|stop" ;;
esac
