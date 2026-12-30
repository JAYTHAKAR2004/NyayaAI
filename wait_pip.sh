#!/bin/bash
while ps aux | grep -v grep | grep -q "pip install torch"; do
    sleep 10
    echo "Still installing..."
done
echo "Install complete"