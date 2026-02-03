#!/usr/bin/env python3
"""
MQTT Test Publisher
Publishes test messages to verify the battery telemetry client.
"""

import json
import time
import paho.mqtt.client as mqtt
from datetime import datetime

# Configuration
MQTT_BROKER = "test.mosquitto.org"
MQTT_PORT = 1883
DEVICE_ID = "max300-test-001"
MQTT_TOPIC = f"allye/battery/{DEVICE_ID}/schedule"


def create_valid_schedule():
    """Create a valid battery schedule message."""
    return {
        "schedule_id": f"uuid-{datetime.now().strftime('%Y%m%d')}-001",
        "device_id": DEVICE_ID,
        "valid_from": "2026-02-03T00:00:00Z",
        "intervals": [
            {"start": "00:00:00", "end": "00:30:00", "mode": 1, "power_kw": 50.0},
            {"start": "00:30:00", "end": "01:00:00", "mode": 2, "power_kw": -30.0},
            {"start": "01:00:00", "end": "02:00:00", "mode": 1, "power_kw": 75.0}
        ]
    }


def create_invalid_power_schedule():
    """Create a schedule with invalid power_kw value."""
    return {
        "schedule_id": f"uuid-{datetime.now().strftime('%Y%m%d')}-002",
        "device_id": DEVICE_ID,
        "valid_from": "2026-02-03T01:00:00Z",
        "intervals": [
            {"start": "00:00:00", "end": "00:30:00", "mode": 1, "power_kw": 150.0},  # Invalid: > 100
            {"start": "00:30:00", "end": "01:00:00", "mode": 2, "power_kw": -200.0}  # Invalid: < -100
        ]
    }


def create_invalid_mode_schedule():
    """Create a schedule with invalid mode value."""
    return {
        "schedule_id": f"uuid-{datetime.now().strftime('%Y%m%d')}-003",
        "device_id": DEVICE_ID,
        "valid_from": "2026-02-03T02:00:00Z",
        "intervals": [
            {"start": "00:00:00", "end": "00:30:00", "mode": 5, "power_kw": 50.0}  # Invalid mode
        ]
    }


def create_missing_field_schedule():
    """Create a schedule missing required fields."""
    return {
        "schedule_id": f"uuid-{datetime.now().strftime('%Y%m%d')}-004",
        "device_id": DEVICE_ID,
        # Missing 'valid_from' field
        "intervals": [
            {"start": "00:00:00", "end": "00:30:00", "mode": 1, "power_kw": 50.0}
        ]
    }


def create_empty_intervals_schedule():
    """Create a schedule with empty intervals."""
    return {
        "schedule_id": f"uuid-{datetime.now().strftime('%Y%m%d')}-005",
        "device_id": DEVICE_ID,
        "valid_from": "2026-02-03T03:00:00Z",
        "intervals": []  # Empty intervals
    }


def create_malformed_json():
    """Create malformed JSON string."""
    return '{"schedule_id": "bad-json", "device_id": "test", missing quotes and bracket'


def on_connect(client, userdata, flags, rc):
    """Callback when connected to MQTT broker."""
    if rc == 0:
        print(f" Connected to MQTT broker: {MQTT_BROKER}:{MQTT_PORT}")
    else:
        print(f" Connection failed with code {rc}")


def on_publish(client, userdata, mid):
    """Callback when message is published."""
    print(f"   Message published (mid: {mid})")


def publish_test_messages():
    """Publish all test messages."""
    # Create MQTT client
    client = mqtt.Client(client_id=f"test_publisher_{int(time.time())}")
    client.on_connect = on_connect
    client.on_publish = on_publish
    
    print("=" * 70)
    print("MQTT Test Publisher - Battery Telemetry")
    print("=" * 70)
    print(f"Broker: {MQTT_BROKER}:{MQTT_PORT}")
    print(f"Topic: {MQTT_TOPIC}")
    print("=" * 70)
    
    try:
        # Connect to broker
        print("\n Connecting to MQTT broker...")
        client.connect(MQTT_BROKER, MQTT_PORT, keepalive=60)
        client.loop_start()
        time.sleep(2)  # Give time to connect
        
        # Test Case 1: Valid schedule
        print("\n Publishing Test Case 1: Valid Schedule")
        print("-" * 70)
        valid_msg = create_valid_schedule()
        print(json.dumps(valid_msg, indent=2))
        result = client.publish(MQTT_TOPIC, json.dumps(valid_msg))
        time.sleep(1)
        
        # Test Case 2: Invalid power_kw
        print("\n Publishing Test Case 2: Invalid power_kw (should fail validation)")
        print("-" * 70)
        invalid_power = create_invalid_power_schedule()
        print(json.dumps(invalid_power, indent=2))
        result = client.publish(MQTT_TOPIC, json.dumps(invalid_power))
        time.sleep(1)
        
        # Test Case 3: Invalid mode
        print("\n Publishing Test Case 3: Invalid mode (should fail validation)")
        print("-" * 70)
        invalid_mode = create_invalid_mode_schedule()
        print(json.dumps(invalid_mode, indent=2))
        result = client.publish(MQTT_TOPIC, json.dumps(invalid_mode))
        time.sleep(1)
        
        # Test Case 4: Missing required field
        print("\n Publishing Test Case 4: Missing required field (should fail validation)")
        print("-" * 70)
        missing_field = create_missing_field_schedule()
        print(json.dumps(missing_field, indent=2))
        result = client.publish(MQTT_TOPIC, json.dumps(missing_field))
        time.sleep(1)
        
        # Test Case 5: Empty intervals
        print("\n Publishing Test Case 5: Empty intervals (should fail validation)")
        print("-" * 70)
        empty_intervals = create_empty_intervals_schedule()
        print(json.dumps(empty_intervals, indent=2))
        result = client.publish(MQTT_TOPIC, json.dumps(empty_intervals))
        time.sleep(1)
        
        # Test Case 6: Malformed JSON
        print("\n Publishing Test Case 6: Malformed JSON (should fail parsing)")
        print("-" * 70)
        malformed = create_malformed_json()
        print(malformed)
        result = client.publish(MQTT_TOPIC, malformed)
        time.sleep(1)
        
        # Test Case 7: Duplicate schedule_id (resend first message)
        print("\n Publishing Test Case 7: Duplicate schedule_id (should be ignored)")
        print("-" * 70)
        print("Resending first message with same schedule_id...")
        result = client.publish(MQTT_TOPIC, json.dumps(valid_msg))
        time.sleep(1)
        
        print("\n" + "=" * 70)
        print(" All test messages published successfully!")
        print("=" * 70)
        print("\nCheck your mqtt_client.py logs to verify:")
        print("  - Test Case 1: Should be STORED successfully")
        print("  - Test Case 2-6: Should FAIL validation with appropriate errors")
        print("  - Test Case 7: Should be IGNORED as duplicate")
        print("=" * 70)
        
    except Exception as e:
        print(f"\n Error: {e}")
    finally:
        client.loop_stop()
        client.disconnect()
        print("\n Disconnected from broker")


if __name__ == "__main__":
    publish_test_messages()
