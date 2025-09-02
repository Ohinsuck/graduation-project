# config.py
import json
import os

CONFIG_PATH = "config.json"

DEFAULT_CONFIG = {
    "valid": True,
    "fan_speed": 50,
    "vert_fixed_angle": 90,
    "vert_rotate_range": 60,
    "horiz_fixed_angle": 90,
    "horiz_rotate_range": 120,
}

def load_config():
    if not os.path.exists(CONFIG_PATH):
        reset_to_initial()
    try:
        with open(CONFIG_PATH, 'r', encoding='utf-8') as f:
            return json.load(f)
    except Exception:
        reset_to_initial()
        with open(CONFIG_PATH, 'r', encoding='utf-8') as f:
            return json.load(f)

def save_cf(key, value):
    config = load_config()
    config[key] = value
    config["valid"] = True
    with open(CONFIG_PATH, 'w', encoding='utf-8') as f:
        json.dump(config, f, ensure_ascii=False, indent=4)

def reset_to_initial():
    with open(CONFIG_PATH, 'w', encoding='utf-8') as f:
        json.dump(DEFAULT_CONFIG, f, ensure_ascii=False, indent=4)
    print("[Config] 기본값으로 초기화 완료")

def apply_config_to_system(system):
    config = load_config()
    system._fan_speed = config.get("fan_speed", 50)
    system.vert_fixed_angle = config.get("vert_fixed_angle", 90)
    system.horiz_fixed_angle = config.get("horiz_fixed_angle", 90)
    system.vert_rotate_range = config.get("vert_rotate_range", 60)
    system.horiz_rotate_range = config.get("horiz_rotate_range", 120)
    print("[Config] 설정값 시스템에 적용 완료")
