#!/bin/bash

# Exit immediately if a command exits with a non-zero status
set -e

# Check if at least one argument is passed
if [ "$#" -lt 1 ]; then
  echo "Usage: $0 <parameter>"
  exit 1
fi

# Capture the parameter
PARAMETER=$1

# Log the parameter
echo "Executing shell script with parameter: $PARAMETER"

# Example logic based on the parameter
case $PARAMETER in
  "SYS")
    echo "Running system-level tasks..."
    # Simulated system task
    uname -a
    ;;
  "USER")
    echo "Running user-level tasks..."
    # Simulated user task
    whoami
    ;;
  "APP")
    echo "Running application tasks..."
    # Simulated application task
    echo "Application is up and running!"
    ;;
  *)
    echo "Invalid parameter: $PARAMETER"
    exit 1
    ;;
esac

echo "Shell script executed successfully!"
