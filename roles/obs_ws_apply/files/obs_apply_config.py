import yaml
import argparse
import re
import sys
import os
from typing import Any, Dict, Optional, List

try:
    import obsws_python as obs
except Exception as e:
    print("ERROR: obsws-python is required. Install with: pip install obsws-python", file=sys.stderr)
    raise

KIND_MAP = {
    "browser_source": "browser_source",
    "image_source": "image_source",
    "window_capture": "window_capture",
    "dshow_input": "dshow_input",
    "wasapi_output_capture": "wasapi_output_capture",
    "wasapi_input_capture": "wasapi_input_capture",
}

DEVICE_PROP_CANDIDATES = ["device_id", "video_device_id", "audio_device_id"]
WINDOW_PROP_NAME = "window"

def kind_to_input_kind(kind: str) -> str:
    return KIND_MAP.get(kind, kind)

class OBS:
    def __init__(self, host: str, port: int, password: str):
        try:
            self.cli = obs.ReqClient(host=host, port=port, password=password, timeout=10.0)
        except Exception as e:
            print(f"ERROR: Failed to connect to OBS WebSocket at {host}:{port}. Make sure OBS is running and WebSocket is enabled.", file=sys.stderr)
            raise

    def get_scene_list(self) -> List[str]:
        res = self.cli.get_scene_list()
        return [s.get("sceneName") for s in res.scenes]

    def ensure_scene(self, name: str):
        scenes = self.get_scene_list()
        if name not in scenes:
            self.cli.create_scene(name)

    def set_current_program_scene(self, name: str):
        self.cli.set_current_program_scene(name)

    def get_input_list(self, input_kind: Optional[str] = None) -> List[Dict[str, Any]]:
        res = self.cli.get_input_list(input_kind=input_kind) if input_kind else self.cli.get_input_list()
        return res.inputs

    def get_input_names(self) -> List[str]:
        return [i["inputName"] for i in self.get_input_list()]

    def ensure_input(self, name: str, kind: str, settings: Dict[str, Any]) -> None:
        input_kind = kind_to_input_kind(kind)
        existing = {i["inputName"]: i for i in self.get_input_list()}
        if name not in existing:
            try:
                scenes = self.get_scene_list()
                if not scenes:
                    self.cli.create_scene("Temp Scene")
                    temp_scene = "Temp Scene"
                else:
                    temp_scene = scenes[0]

                self.cli.create_input(
                    sceneName=temp_scene,
                    inputName=name,
                    inputKind=input_kind,
                    inputSettings=settings,
                    sceneItemEnabled=False,
                )

                print(f"[INFO] Input '{name}' created in temp scene '{temp_scene}' - will add to target scenes", file=sys.stderr)
                print(f"[INFO] Created input '{name}' of type '{input_kind}'", file=sys.stderr)
            except Exception as e:
                print(f"[ERROR] Failed to create input '{name}': {e}", file=sys.stderr)
                raise
        else:
            self.cli.set_input_settings(name=name, settings=settings, overlay=True)
            print(f"[INFO] Updated settings for existing input '{name}'", file=sys.stderr)


    def get_input_settings(self, name: str) -> Dict[str, Any]:
        res = self.cli.get_input_settings(inputName=name)
        return res.inputSettings or {}

    def set_input_settings(self, name: str, settings: Dict[str, Any], overlay: bool=True) -> None:
        self.cli.set_input_settings(name=name, settings=settings, overlay=overlay)

    def get_input_properties_list(self, input_name: str, property_name: str):
        try:
            res = self.cli.get_input_properties_list_property_items(inputName=input_name, propertyName=property_name)
            return res.propertyItems or []
        except Exception as e:
            print(f"[WARN] Could not query property '{property_name}' for input '{input_name}': {e}", file=sys.stderr)
            return []

    def get_scene_item_id(self, scene: str, source_name: str):
        try:
            res = self.cli.get_scene_item_id(scene_name=scene, source_name=source_name)
            scene_item_id = getattr(res, 'sceneItemId', None) or getattr(res, 'scene_item_id', None) or getattr(res, 'id', None)
            return scene_item_id
        except Exception:
            return None

    def ensure_scene_item(self, scene: str, source_name: str) -> int:
        scene_item_id = self.get_scene_item_id(scene, source_name)
        if scene_item_id is not None:
            print(f"[INFO] Found existing scene item for '{source_name}' in scene '{scene}' (ID: {scene_item_id})", file=sys.stderr)
            return scene_item_id

        input_list = self.get_input_list()
        input_names = [i["inputName"] for i in input_list]
        if source_name not in input_names:
            print(f"[ERROR] Source '{source_name}' does not exist. Available inputs: {input_names}", file=sys.stderr)
            raise ValueError(f"Source '{source_name}' does not exist")

        try:
            res = self.cli.create_scene_item(scene_name=scene, source_name=source_name)
            scene_item_id = getattr(res, 'sceneItemId', None) or getattr(res, 'scene_item_id', None) or getattr(res, 'id', None)
            if scene_item_id is None:
                print(f"[DEBUG] Available attributes on response: {dir(res)}", file=sys.stderr)
                raise ValueError(f"Could not find scene item ID in response: {res}")
            print(f"[INFO] Created scene item for '{source_name}' in scene '{scene}' (ID: {scene_item_id})", file=sys.stderr)
            return scene_item_id
        except Exception as e:
            print(f"[ERROR] Failed to create scene item for '{source_name}' in scene '{scene}': {e}", file=sys.stderr)
            raise


    def set_scene_item_transform(self, scene: str, scene_item_id: int, transform: Dict[str, Any]) -> None:
        self.cli.set_scene_item_transform(scene_name=scene, item_id=scene_item_id, transform=transform)

    def set_stream_service(self, service_type: str, settings: Dict[str, Any]):
        self.cli.set_stream_service_settings(streamServiceType=service_type, streamServiceSettings=settings)

    def get_stream_status(self) -> Dict[str, Any]:
        res = self.cli.get_stream_status()
        return {"active": res.outputActive}

    def start_stream(self):
        self.cli.start_stream()

    def stop_stream(self):
        self.cli.stop_stream()

    def get_record_status(self) -> Dict[str, Any]:
        res = self.cli.get_record_status()
        return {"active": res.outputActive, "paused": res.outputPaused}

    def start_record(self):
        self.cli.start_record()

    def stop_record(self):
        self.cli.stop_record()

    def start_virtual_cam(self):
        self.cli.start_virtual_cam()

    def stop_virtual_cam(self):
        self.cli.stop_virtual_cam()

    def set_studio_mode(self, enabled: bool):
        self.cli.set_studio_mode_enabled(enabled)

    def get_current_program_scene_name(self) -> str:
        res = self.cli.get_current_program_scene()
        return res.currentProgramSceneName

    def close(self):
        """Close the WebSocket connection"""
        if hasattr(self.cli, 'disconnect'):
            self.cli.disconnect()
        elif hasattr(self.cli, 'ws'):
            self.cli.ws.close()



def reconcile_inputs(obscli: OBS, inputs_cfg: Dict[str, Any]):
    for in_name, entry in inputs_cfg.items():
        kind = entry.get("kind")
        settings = entry.get("settings", {})
        obscli.ensure_input(in_name, kind, settings)

    for in_name, entry in inputs_cfg.items():
        kind = kind_to_input_kind(entry.get("kind"))
        settings = entry.get("settings", {})
        updated_settings = dict(settings) if settings else {}

        friendly_name = settings.get("device_name") or settings.get("video_device_name") or settings.get("audio_device_name")
        if friendly_name and kind in ("dshow_input", "wasapi_output_capture", "wasapi_input_capture"):
            for prop in DEVICE_PROP_CANDIDATES:
                items = obscli.get_input_properties_list(in_name, prop)
                if not items:
                    continue
                match = next((it for it in items if it.get("itemName") == friendly_name), None)
                if match:
                    updated_settings[prop] = match.get("itemValue")
                    break

        window_regex = settings.get("window_regex")
        if window_regex and kind == "window_capture":
            items = obscli.get_input_properties_list(in_name, WINDOW_PROP_NAME)
            if items:
                try:
                    pattern = re.compile(window_regex)
                    match = next((it for it in items if pattern.search(it.get("itemName", ""))), None)
                    if match:
                        updated_settings[WINDOW_PROP_NAME] = match.get("itemValue")
                except re.error as e:
                    print(f"[WARN] Invalid window_regex '{window_regex}' for input '{in_name}': {e}", file=sys.stderr)

        if updated_settings != settings:
            obscli.set_input_settings(in_name, updated_settings, overlay=True)

def reconcile_scenes(obscli: OBS, scenes_cfg: Dict[str, Any]):
    for scene_name in scenes_cfg.keys():
        obscli.ensure_scene(scene_name)

    for scene_name, items in scenes_cfg.items():
        if not isinstance(items, list):
            continue
        for item in items:
            source_name = item.get("name")
            if not source_name:
                continue
            scene_item_id = obscli.ensure_scene_item(scene_name, source_name)
            transform = item.get("transform")
            if transform:
                obscli.set_scene_item_transform(scene_name, scene_item_id, transform)

def reconcile_streaming(obscli: OBS, stream_cfg: Dict[str, Any], status_cfg: Dict[str, Any]):
    if not stream_cfg:
        return
    stype = stream_cfg.get("streamServiceType", "rtmp_common")
    ssettings = stream_cfg.get("streamServiceSettings", {})
    try:
        obscli.set_stream_service(stype, ssettings)
    except Exception as e:
        print(f"[WARN] Could not set stream service settings: {e}", file=sys.stderr)

    desired_stream = (status_cfg or {}).get("streaming")
    desired_record = (status_cfg or {}).get("recording")

    try:
        st = obscli.get_stream_status()
        active = st.get("active", False)
        if desired_stream == "started" and not active:
            obscli.start_stream()
        elif desired_stream == "stopped" and active:
            obscli.stop_stream()
    except Exception as e:
        print(f"[WARN] Could not control streaming: {e}", file=sys.stderr)

    try:
        rs = obscli.get_record_status()
        r_active = rs.get("active", False)
        if desired_record == "started" and not r_active:
            obscli.start_record()
        elif desired_record == "stopped" and r_active:
            obscli.stop_record()
    except Exception as e:
        print(f"[WARN] Could not control recording: {e}", file=sys.stderr)

def reconcile_outputs(obscli: OBS, outputs_cfg: List[Dict[str, Any]]):
    if not outputs_cfg:
        return
    for out in outputs_cfg:
        kind = out.get("outputKind")
        active = out.get("outputActive", False)
        try:
            if kind == "virtualcam_output":
                if active:
                    obscli.start_virtual_cam()
                else:
                    obscli.stop_virtual_cam()
        except Exception as e:
            print(f"[WARN] Could not control output '{kind}': {e}", file=sys.stderr)

def reconcile_settings(obscli: OBS, settings_cfg: Dict[str, Any]):
    if not settings_cfg:
        return
    if "studioMode" in settings_cfg:
        try:
            obscli.set_studio_mode(bool(settings_cfg["studioMode"]))
        except Exception as e:
            print(f"[WARN] Could not set studio mode: {e}", file=sys.stderr)

def apply_config(cfg: Dict[str, Any], host: str, port: int, password: str):
    client = OBS(host, port, password)

    try:
        inputs_cfg = cfg.get("inputs", {})
        scenes_cfg = cfg.get("scenes", {})
        outputs_cfg = cfg.get("outputs", [])
        stream_cfg = cfg.get("stream", {})
        status_cfg = cfg.get("status", {})
        settings_cfg = cfg.get("settings", {})
        current_scene = cfg.get("currentScene")

        print(f"[INFO] Starting OBS configuration with {len(inputs_cfg)} inputs and {len(scenes_cfg)} scenes", file=sys.stderr)

        print("[INFO] Step 1: Creating scenes...", file=sys.stderr)
        for scene_name in scenes_cfg.keys():
            client.ensure_scene(scene_name)
            print(f"[INFO] Ensured scene: '{scene_name}'", file=sys.stderr)

        print("[INFO] Step 2: Creating/updating inputs...", file=sys.stderr)
        reconcile_inputs(client, inputs_cfg)

        print("[INFO] Step 3: Adding inputs to scenes...", file=sys.stderr)
        for scene_name, items in scenes_cfg.items():
            if not isinstance(items, list):
                print(f"[WARN] Scene '{scene_name}' items is not a list, skipping", file=sys.stderr)
                continue
            print(f"[INFO] Processing scene '{scene_name}' with {len(items)} items", file=sys.stderr)
            for item in items:
                source_name = item.get("name")
                if not source_name:
                    print(f"[WARN] Scene item in '{scene_name}' has no name, skipping", file=sys.stderr)
                    continue
                try:
                    scene_item_id = client.ensure_scene_item(scene_name, source_name)
                    transform = item.get("transform")
                    if transform:
                        client.set_scene_item_transform(scene_name, scene_item_id, transform)
                        print(f"[INFO] Applied transform to '{source_name}' in scene '{scene_name}'", file=sys.stderr)
                except Exception as e:
                    print(f"[ERROR] Failed to add '{source_name}' to scene '{scene_name}': {e}", file=sys.stderr)

        print("[INFO] Step 4: Setting current scene...", file=sys.stderr)
        if current_scene:
            try:
                client.set_current_program_scene(current_scene)
                print(f"[INFO] Set current scene to '{current_scene}'", file=sys.stderr)
            except Exception as e:
                print(f"[WARN] Could not set current scene '{current_scene}': {e}", file=sys.stderr)

        print("[INFO] Step 5: Applying outputs, streaming, and settings...", file=sys.stderr)
        reconcile_outputs(client, outputs_cfg)
        reconcile_streaming(client, stream_cfg, status_cfg)
        reconcile_settings(client, settings_cfg)

        print("[INFO] OBS configuration completed successfully!", file=sys.stderr)
    finally:
        client.close()



def main():
    parser = argparse.ArgumentParser(description="Apply declarative YAML config to OBS via obs-websocket 5.x")
    parser.add_argument("config", help="Path to YAML config")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=4455)
    parser.add_argument("--password", default="")
    args = parser.parse_args()

    config_path = os.path.abspath(os.path.expanduser(args.config))

    if not os.path.exists(config_path):
        print(f"ERROR: Config file '{config_path}' does not exist", file=sys.stderr)
        sys.exit(1)

    try:
        print(config_path)
        with open(config_path, "r", encoding="utf-8") as f:
            cfg = yaml.safe_load(f)
    except Exception as e:
        print(f"ERROR: Failed to load config file '{config_path}': {e}", file=sys.stderr)
        sys.exit(1)

    if not cfg:
        print(f"ERROR: Config file '{config_path}' is empty or invalid", file=sys.stderr)
        sys.exit(1)

    try:
        apply_config(cfg, args.host, args.port, args.password)
        print("Configuration applied successfully!")
    except Exception as e:
        print(f"ERROR: Failed to apply configuration: {e}", file=sys.stderr)
        sys.exit(1)

if __name__ == "__main__":
    main()
