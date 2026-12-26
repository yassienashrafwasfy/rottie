#!/bin/bash
# all.sh WAVE writers judges
P=${PYTHON:-python3}; w=$1
$P run.py write $w 9999 $2 && $P run.py write $w 9999 $2 && $P build.py make $w && $P run.py judge $w $3 1 && $P run.py judge $w $3 1 && $P build.py blocks2 $w && $P run.py judge $w $3 2 && $P run.py judge $w $3 2 && $P build.py score $w; echo "END $w $?"
