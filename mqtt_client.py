#!/usr/bin/env python3
"""
MQTT Battery Telemetry Client
Receives, validates, and stores battery schedule messages via MQTT.
"""

import json
import sqlite3
import logging
import time
from datetime import datetime
from typing import Dict, Optional, Any
import paho.mqtt.client as mqtt

# Configuration
MQTT_BROKER = "test.mosquitto.org"
MQTT_PORT = 1883
MQTT_TOPIC = "allye/battery/+/schedule"  # + is wildcard for any device_id
DATABASE_NAME = "battery_schedules.db"
RECONNECT_DELAY = 5  # seconds

# Setup logging
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(levelname)s - %(message)s',
    datefmt='%Y-%m-%d %H:%M:%S'
)
logger = logging.getLogger(__name__)


class BatteryScheduleValidator:
    """Validates battery schedule messages according to specifications."""
    
    VALID_MODES = [1, 2]  # 1 = charge, 2 = discharge
    MIN_POWER_KW = -100.0
    MAX_POWER_KW = 100.0
    
    @staticmethod
    def validate_schedule(data: Dict[str, Any]) -> tuple[bool, Optional[str]]:
        """
        Validate a battery schedule message.
        
        Returns:
            tuple: (is_valid, error_message)
        """
        # Check required fields
        required_fields = ['schedule_id', 'device_id', 'valid_from', 'intervals']
        for field in required_fields:
            if field not in data:
                return False, f"Missing required field: {field}"
        
        # Validate intervals is non-empty list
        intervals = data.get('intervals')
        if not isinstance(intervals, list):
            return False, "intervals must be a list"
        
        if len(intervals) == 0:
            return False, "intervals must be non-empty"
        
        # Validate each interval
        for idx, interval in enumerate(intervals):
            # Check required interval fields
            interval_fields = ['start', 'end', 'mode', 'power_kw']
            for field in interval_fields:
                if field not in interval:
                    return False, f"Interval {idx}: missing field '{field}'"
            
            # Validate mode
            mode = interval.get('mode')
            if mode not in BatteryScheduleValidator.VALID_MODES:
                return False, f"Interval {idx}: mode must be 1 (charge) or 2 (discharge), got {mode}"
            
            # Validate power_kw
            try:
                power_kw = float(interval.get('power_kw'))
                if power_kw < BatteryScheduleValidator.MIN_POWER_KW or power_kw > BatteryScheduleValidator.MAX_POWER_KW:
                    return False, f"Interval {idx}: power_kw must be between -100 and +100, got {power_kw}"
            except (TypeError, ValueError):
                return False, f"Interval {idx}: power_kw must be a valid number"
        
        # Validate valid_from is a valid ISO datetime
        try:
            datetime.fromisoformat(data['valid_from'].replace('Z', '+00:00'))
        except (ValueError, AttributeError):
            return False, f"valid_from must be a valid ISO 8601 datetime"
        
        return True, None


class BatteryScheduleDatabase:
    """Manages SQLite database for battery schedules."""
    
    def __init__(self, db_name: str = DATABASE_NAME):
        self.db_name = db_name
        self.init_database()
    
    def init_database(self):
        """Initialize database schema."""
        try:
            with sqlite3.connect(self.db_name) as conn:
                cursor = conn.cursor()
                
                # Create schedules table
                cursor.execute('''
                    CREATE TABLE IF NOT EXISTS schedules (
                        id INTEGER PRIMARY KEY AUTOINCREMENT,
                        schedule_id TEXT UNIQUE NOT NULL,
                        device_id TEXT NOT NULL,
                        valid_from TEXT NOT NULL,
                        received_at TEXT NOT NULL,
                        raw_message TEXT NOT NULL
                    )
                ''')
                
                # Create intervals table
                cursor.execute('''
                    CREATE TABLE IF NOT EXISTS intervals (
                        id INTEGER PRIMARY KEY AUTOINCREMENT,
                        schedule_id TEXT NOT NULL,
                        start_time TEXT NOT NULL,
                        end_time TEXT NOT NULL,
                        mode INTEGER NOT NULL,
                        power_kw REAL NOT NULL,
                        FOREIGN KEY (schedule_id) REFERENCES schedules(schedule_id)
                    )
                ''')
                
                # Create indexes for better query performance
                cursor.execute('''
                    CREATE INDEX IF NOT EXISTS idx_schedule_id 
                    ON schedules(schedule_id)
                ''')
                
                cursor.execute('''
                    CREATE INDEX IF NOT EXISTS idx_device_id 
                    ON schedules(device_id)
                ''')
                
                conn.commit()
                logger.info(f"Database initialized: {self.db_name}")
        
        except sqlite3.Error as e:
            logger.error(f"Database initialization error: {e}")
            raise
    
    def store_schedule(self, schedule_data: Dict[str, Any]) -> bool:
        """
        Store a validated schedule in the database.
        
        Returns:
            bool: True if stored successfully, False if duplicate
        """
        try:
            with sqlite3.connect(self.db_name) as conn:
                cursor = conn.cursor()
                
                # Check for duplicate schedule_id
                cursor.execute(
                    'SELECT schedule_id FROM schedules WHERE schedule_id = ?',
                    (schedule_data['schedule_id'],)
                )
                
                if cursor.fetchone():
                    logger.warning(f"Duplicate schedule_id ignored: {schedule_data['schedule_id']}")
                    return False
                
                # Insert schedule
                cursor.execute('''
                    INSERT INTO schedules (schedule_id, device_id, valid_from, received_at, raw_message)
                    VALUES (?, ?, ?, ?, ?)
                ''', (
                    schedule_data['schedule_id'],
                    schedule_data['device_id'],
                    schedule_data['valid_from'],
                    datetime.utcnow().isoformat() + 'Z',
                    json.dumps(schedule_data)
                ))
                
                # Insert intervals
                for interval in schedule_data['intervals']:
                    cursor.execute('''
                        INSERT INTO intervals (schedule_id, start_time, end_time, mode, power_kw)
                        VALUES (?, ?, ?, ?, ?)
                    ''', (
                        schedule_data['schedule_id'],
                        interval['start'],
                        interval['end'],
                        interval['mode'],
                        interval['power_kw']
                    ))
                
                conn.commit()
                logger.info(f"Schedule stored successfully: {schedule_data['schedule_id']}")
                return True
        
        except sqlite3.Error as e:
            logger.error(f"Database storage error: {e}")
            return False


class MQTTBatteryClient:
    """MQTT client for receiving battery telemetry data."""
    
    def __init__(self):
        self.client = mqtt.Client(client_id=f"allye_battery_client_{int(time.time())}")
        self.database = BatteryScheduleDatabase()
        self.validator = BatteryScheduleValidator()
        self.connected = False
        
        # Setup MQTT callbacks
        self.client.on_connect = self.on_connect
        self.client.on_disconnect = self.on_disconnect
        self.client.on_message = self.on_message
    
    def on_connect(self, client, userdata, flags, rc):
        """Callback when connected to MQTT broker."""
        if rc == 0:
            self.connected = True
            logger.info(f"Connected to MQTT broker: {MQTT_BROKER}:{MQTT_PORT}")
            
            # Subscribe to topic
            client.subscribe(MQTT_TOPIC)
            logger.info(f"Subscribed to topic: {MQTT_TOPIC}")
        else:
            self.connected = False
            logger.error(f"Connection failed with code {rc}")
    
    def on_disconnect(self, client, userdata, rc):
        """Callback when disconnected from MQTT broker."""
        self.connected = False
        if rc != 0:
            logger.warning(f"Unexpected disconnection (code {rc}). Will attempt to reconnect...")
    
    def on_message(self, client, userdata, msg):
        """Callback when a message is received."""
        try:
            logger.info(f"Message received on topic: {msg.topic}")
            
            # Parse JSON
            try:
                data = json.loads(msg.payload.decode('utf-8'))
                logger.debug(f"Parsed message: {json.dumps(data, indent=2)}")
            except json.JSONDecodeError as e:
                logger.error(f"Malformed JSON received: {e}")
                logger.error(f"Raw payload: {msg.payload.decode('utf-8', errors='replace')}")
                return
            
            # Validate message
            is_valid, error_message = self.validator.validate_schedule(data)
            
            if not is_valid:
                logger.error(f"Validation failed: {error_message}")
                logger.error(f"Invalid message: {json.dumps(data, indent=2)}")
                return
            
            logger.info(f"Message validated successfully: {data.get('schedule_id')}")
            
            # Store in database
            if self.database.store_schedule(data):
                logger.info(f"Schedule stored: {data.get('schedule_id')} for device {data.get('device_id')}")
            
        except Exception as e:
            logger.error(f"Unexpected error processing message: {e}", exc_info=True)
    
    def connect(self):
        """Connect to MQTT broker with retry logic."""
        while True:
            try:
                logger.info(f"Attempting to connect to {MQTT_BROKER}:{MQTT_PORT}...")
                self.client.connect(MQTT_BROKER, MQTT_PORT, keepalive=60)
                break
            except Exception as e:
                logger.error(f"Connection failed: {e}")
                logger.info(f"Retrying in {RECONNECT_DELAY} seconds...")
                time.sleep(RECONNECT_DELAY)
    
    def run(self):
        """Start the MQTT client loop."""
        self.connect()
        
        logger.info("Starting MQTT client loop...")
        logger.info("Press Ctrl+C to stop")
        
        try:
            # loop_forever() will handle reconnection automatically
            self.client.loop_forever()
        except KeyboardInterrupt:
            logger.info("Shutting down gracefully...")
            self.client.disconnect()
            logger.info("Client stopped")


def main():
    """Main entry point."""
    logger.info("=" * 60)
    logger.info("MQTT Battery Telemetry Client Starting")
    logger.info("=" * 60)
    
    client = MQTTBatteryClient()
    client.run()


if __name__ == "__main__":
    main()
