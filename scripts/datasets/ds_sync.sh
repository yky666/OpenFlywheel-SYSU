#!/bin/sh
# From a machine that reaches the scan host: sum the scans and write them into the platform inventory.
# Behind the gateway (src/real2sim_platform/SPLIT.md) the inventory sits next to the scan and is replaced there in
# place (INVENTORY, read live by data_service.py); while there is no such file, the platform runs alone on 5090-2 and
# the inventory is published there.
set -e
RUN=/data/robodojo-runs/dataset-scan-20261030
SCAN=${SCAN_HOST:-dsw-1}  # any machine with the OSS mount; summaries are read from there
INVENTORY=${INVENTORY:-/mnt/workspace/r2s-data/state/dataset_inventory.json}
CHECK="$(dirname "$0")/../../src/real2sim_platform/test_dataset_catalog.cjs"
ssh -o BatchMode=yes $SCAN 'cd /root && { [ ! -f dsw1_queue.log ] || cp dsw1_queue.log /mnt/data/datasets/_stats/_logs/; } && python3 ds_report.py > /mnt/data/datasets/_stats/_logs/report.txt'
if ssh -o BatchMode=yes $SCAN "test -f $INVENTORY"; then
    scp -q "$(dirname "$0")/ds_apply.py" $SCAN:/root/ds_apply.py
    ssh -o BatchMode=yes $SCAN "cd /root && cp $INVENTORY ds_before.json && python3 ds_apply.py ds_before.json /mnt/data/datasets/_stats ds_new.json"
    scp -q $SCAN:/root/ds_new.json /tmp/ds_inventory_new.json
    node "$CHECK" /tmp/ds_inventory_new.json
    ssh -o BatchMode=yes $SCAN "cp $INVENTORY $INVENTORY.bak-\$(date +%Y%m%d-%H%M%S) && cp /root/ds_new.json $INVENTORY.tmp && mv $INVENTORY.tmp $INVENTORY"
else
    ssh -o BatchMode=yes $SCAN 'cd /mnt/data/datasets/_stats && tar -czf - */summary.json' > /tmp/ds_summaries.tgz
    ssh 5090-2 "mkdir -p $RUN/summaries && rm -rf $RUN/summaries/*" && ssh 5090-2 "tar -xzf - -C $RUN/summaries" < /tmp/ds_summaries.tgz
    scp -q "$(dirname "$0")/ds_apply.py" 5090-2:$RUN/ds_apply.py
    ssh 5090-2 "cd $RUN && cp /data/r2s-platform/state/output/dataset_inventory.json before.json && python3 ds_apply.py before.json summaries dataset_inventory.json"
    scp -q 5090-2:$RUN/dataset_inventory.json /tmp/ds_inventory_new.json
    node "$CHECK" /tmp/ds_inventory_new.json
    ssh 5090-2 "r2s publish $RUN/dataset_inventory.json output/dataset_inventory.json | tail -1"
fi
ssh -o BatchMode=yes $SCAN 'cat /mnt/data/datasets/_stats/_logs/report.txt; grep -h "###" /mnt/data/datasets/_stats/_logs/*.log | tail -2'
