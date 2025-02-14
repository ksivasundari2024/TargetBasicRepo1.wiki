import argparse
import json

def main():
    # Parse command-line arguments
    parser = argparse.ArgumentParser(description="Process configuration values.")
    parser.add_argument("--string", required=True, help="String value from the JSON file")
    parser.add_argument("--number", required=True, type=int, help="Number value from the JSON file")
    parser.add_argument("--array_of_number", required=True, help="Array of numbers from the JSON file")
    parser.add_argument("--array_of_string", required=True, help="Array of strings from the JSON file")
    args = parser.parse_args()

    # Print the values
    print("Configuration Values:")
    print(f"String: {args.string}")
    print(f"Number: {args.number}")
    print(f"Array of Number: {json.loads(args.array_of_number)}")
    print(f"Array of String: {json.loads(args.array_of_string)}")

if __name__ == "__main__":
    main()
