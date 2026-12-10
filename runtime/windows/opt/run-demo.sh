#!/bin/bash
set -e
systemctl start tokenfactory-glm tokenfactory-qwen tokenfactory-factory tokenfactory-catalog tokenfactory-constellation tokenfactory-model-broker tokenfactory-workers
exec sleep infinity
