from __future__ import annotations

import importlib.util
import json
import subprocess
import sys
import tarfile
import tempfile
import unittest
from unittest.mock import patch
from pathlib import Path

from PIL import Image


SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "resource_pipeline.py"
SPEC = importlib.util.spec_from_file_location("resource_pipeline", SCRIPT)
PIPELINE = importlib.util.module_from_spec(SPEC)
assert SPEC.loader is not None
SPEC.loader.exec_module(PIPELINE)


class ResourcePipelineTests(unittest.TestCase):
    fixed_states = [
        "boot",
        "standby",
        "listening",
        "thinking",
        "speaking",
        "processing",
        "error",
        "upgrade",
    ]

    def create_source(self, root: Path, size: tuple[int, int] = (206, 206)) -> Path:
        source = root / "source"
        (source / "gif").mkdir(parents=True)
        (source / "actions").mkdir()
        (source / "sound").mkdir()
        records = []
        for order, resource_id in enumerate(self.fixed_states):
            Image.new("RGB", size, (order * 20, 200, 30)).save(
                source / "gif" / f"{resource_id}.gif",
                save_all=True,
                duration=100,
                loop=0,
            )
            records.append(
                {
                    "source_record_id": f"rec-{resource_id}",
                    "source_label": f"watcher-{resource_id}",
                    "display_name": resource_id,
                    "display_names": {
                        "zh-Hans": resource_id,
                        "en": resource_id.title(),
                        "ja": resource_id,
                    },
                    "resource_id": resource_id,
                    "order": order,
                    "gif": f"gif/{resource_id}.gif",
                    "action": None,
                    "sound": None,
                }
            )
        future_order = len(records)
        future_id = "future_expression"
        Image.new("RGB", size, (30, 90, 220)).save(
            source / "gif" / f"{future_id}.gif",
            save_all=True,
            duration=100,
            loop=0,
        )
        records.append(
            {
                "source_record_id": "rec-future-expression",
                "source_label": "watcher-future-expression",
                "display_name": "future expression",
                "display_names": {
                    "zh-Hans": "未来表情",
                    "en": "Future Expression",
                    "ja": "未来の表情",
                },
                "resource_id": future_id,
                "order": future_order,
                "gif": f"gif/{future_id}.gif",
                "action": None,
                "sound": None,
            }
        )
        action = {
            "scene_name": "Scene",
            "frame_start": 0,
            "frame_end": 10,
            "fps": 10,
            "animated_objects": [
                {
                    "keyframe_data": [
                        {"frame_number": 0, "active_axis": "x", "rotation_angle": 90},
                        {"frame_number": 10, "active_axis": "z", "rotation_angle": 0},
                    ]
                }
            ],
        }
        (source / "actions" / "boot.json").write_text(json.dumps(action), encoding="utf-8")
        (source / "sound" / "boot.pcm").write_bytes(b"\x00\x00\x01\x00")
        records[0]["action"] = "actions/boot.json"
        records[0]["sound"] = "sound/boot.mp3"
        (source / "feishu-snapshot.json").write_text(
            json.dumps(
                {
                    "schema_version": 1,
                    "source": "Watcher expression overview",
                    "imported_at": "2026-11-26T00:00:00Z",
                    "records": records,
                },
                ensure_ascii=False,
            ),
            encoding="utf-8",
        )
        return source

    def test_build_validate_and_package_flat_root_bundle_without_desktop(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            source = self.create_source(root)
            bundle = root / "bundle"
            mobile = root / "mobile"
            result = PIPELINE.build_resources(source, source / "sound", bundle, mobile, "v0.1.1")
            self.assertEqual(9, result["expressions"])
            catalog = json.loads((bundle / "catalog.json").read_text(encoding="utf-8"))
            self.assertEqual(3, catalog["schema_version"])
            self.assertEqual("watche-sd-catalog", catalog["format"])
            self.assertEqual("v0.1.1", catalog["version"])
            boot = next(item for item in catalog["expressions"] if item["id"] == "boot")
            self.assertEqual("anim/boot.animpack", boot["assets"]["animation"]["path"])
            self.assertEqual("actions/boot.json", boot["assets"]["action"]["path"])
            self.assertEqual("sfx/boot.pcm", boot["assets"]["sound"]["path"])
            boot_pack = bundle / "anim" / "boot.animpack"
            self.assertTrue(boot_pack.is_file())
            self.assertTrue((bundle / "actions" / "boot.json").is_file())
            self.assertTrue((bundle / "sfx" / "boot.pcm").is_file())
            self.assertFalse((bundle / "assets").exists())
            self.assertFalse((bundle / "official_catalog.json").exists())
            boot_header, _ = PIPELINE.decode_animpack(boot_pack)
            self.assertEqual(0, boot_header["loop"])
            self.assertEqual(3, boot_header["version"])
            self.assertEqual("animpack-v3", boot["assets"]["animation"]["format"])
            self.assertEqual(
                set(self.fixed_states),
                set(json.loads((bundle / "fixed_states.json").read_text(encoding="utf-8"))["states"]),
            )
            manifest = json.loads((bundle / "resource_manifest.json").read_text(encoding="utf-8"))
            self.assertEqual(3, manifest["schema_version"])
            self.assertEqual(3, manifest["layout_revision"])
            self.assertEqual("v0.1.1", manifest["bundle_version"])
            self.assertEqual("/", manifest["compatibility"]["layout"])
            self.assertEqual("animpack-v3", manifest["compatibility"]["animation"]["format"])
            self.assertEqual("animpack-v3", manifest["contents"]["assets"]["format"])

            validated = PIPELINE.validate_resources(source, bundle, mobile)
            self.assertEqual(9, validated["expressions"])
            self.assertEqual(1, validated["dynamic_expressions"])
            self.assertEqual(9, validated["device_first_frames"])

            mobile_catalog = json.loads((mobile / "mobile_catalog.json").read_text(encoding="utf-8"))
            self.assertEqual(1, mobile_catalog["schema_version"])
            self.assertEqual("watche-mobile-expression-catalog", mobile_catalog["format"])
            self.assertEqual("v0.1.1", mobile_catalog["version"])
            mobile_future = next(
                item for item in mobile_catalog["expressions"] if item["id"] == "future_expression"
            )
            self.assertEqual(
                {
                    "zh-Hans": "未来表情",
                    "en": "Future Expression",
                    "ja": "未来の表情",
                },
                mobile_future["display_names"],
            )
            self.assertTrue((mobile / "gif" / "boot.gif").is_file())

            ota = PIPELINE.package_resources(bundle, mobile, root / "dist", "v0.1.1")
            self.assertEqual(4, ota["schema_version"])
            self.assertEqual(3, ota["layout_revision"])
            self.assertNotIn("desktop", ota)
            self.assertNotIn("protocol", ota)
            self.assertEqual("catalog.json", ota["catalog"]["name"])
            self.assertEqual("watche-sd-resources-v0.1.1.tar.gz", ota["archive"]["name"])
            self.assertEqual(11, ota["archive"]["object_count"])
            version_dir = root / "dist" / "v0.1.1"
            self.assertTrue((version_dir / "watche-sd-resources-v0.1.1.tar.gz").is_file())
            self.assertTrue((version_dir / "catalog.json").is_file())
            self.assertTrue((version_dir / "mobile_catalog.json").is_file())
            self.assertTrue((version_dir / "mobile" / "gif" / "boot.gif").is_file())
            self.assertFalse((version_dir / "desktop_catalog.json").exists())
            self.assertFalse((version_dir / "official_catalog.json").exists())

            with tarfile.open(version_dir / "watche-sd-resources-v0.1.1.tar.gz", "r:gz") as archive:
                members = set(archive.getnames())
            self.assertIn("anim/boot.animpack", members)
            self.assertIn("actions/boot.json", members)
            self.assertIn("sfx/boot.pcm", members)
            self.assertIn("catalog.json", members)
            self.assertIn("fixed_states.json", members)
            self.assertIn("resource_manifest.json", members)
            self.assertFalse(any(name.startswith("assets/") for name in members))

            self.assertEqual("mobile_catalog.json", ota["mobile"]["catalog"]["name"])
            self.assertEqual(9, ota["mobile"]["assets"]["count"])
            self.assertEqual("global", ota["region"])
            self.assertTrue(ota["mobile"]["assets"]["base_url"].startswith("https://raw.githubusercontent.com/"))
            cn_root = root / "dist" / "cn" / "WatcherRobot" / "sd"
            cn = PIPELINE.read_json(cn_root / "latest.json")
            self.assertEqual("cn", cn["region"])
            self.assertNotIn("github", json.dumps(cn))
            self.assertNotIn("download.orulink.cn", json.dumps(ota))
            for asset in (ota["archive"], ota["catalog"], ota["mobile"]["catalog"]):
                self.assertEqual(asset["url"], asset["github_url"])
            self.assertEqual(ota["mobile"]["assets"]["base_url"], ota["mobile"]["assets"]["github_base_url"])
            self.assertNotIn("tos_", json.dumps(ota))
            self.assertEqual(cn["archive"]["sha256"], ota["archive"]["sha256"])
            self.assertEqual("https://download.orulink.cn/WatcherRobot/sd/v0.1.1/mobile/gif/", cn["mobile"]["assets"]["base_url"])
            self.assertEqual("v0.1.1", PIPELINE.read_json(cn_root / "releases.json")["releases"][0]["version"])

            snapshot = PIPELINE.read_json(source / "feishu-snapshot.json")
            self.assertEqual(snapshot["imported_at"], ota["published_at"])
            with tarfile.open(version_dir / ota["archive"]["name"]) as package:
                self.assertTrue(all(member.mode == 0o644 for member in package))
            stale = cn_root / ota["version"] / "mobile/gif/removed.gif"
            stale.write_bytes(b"stale")
            PIPELINE.stage_cn_release(version_dir, ota, cn_root, None)
            self.assertFalse(stale.exists())

            previous = root / "previous.json"
            PIPELINE.write_json(previous, {"releases": [{"version": "v0.1.0", "published_at": ota["published_at"]}]})
            resume = [sys.executable, str(SCRIPT), "stage-cn", "--dist-root", str(root / "dist"),
                      "--version", ota["version"], "--cn-index", str(previous)]
            subprocess.run(resume, check=True, capture_output=True)
            releases = PIPELINE.read_json(cn_root / "releases.json")["releases"]
            self.assertEqual(["v0.1.1", "v0.1.0"], [r["version"] for r in releases])
            pointer = (cn_root / "latest.json").read_bytes()
            archive_path = version_dir / ota["archive"]["name"]
            archive_bytes = archive_path.read_bytes()
            archive_path.write_bytes(b"truncated")
            failed = subprocess.run(resume, capture_output=True, text=True)
            self.assertEqual(1, failed.returncode)
            self.assertIn("differs from manifest", failed.stderr)
            self.assertEqual(pointer, (cn_root / "latest.json").read_bytes())
            archive_path.write_bytes(archive_bytes)

            later = root / "later.json"
            PIPELINE.write_json(later, {"releases": [{"version": "v0.10.0", "published_at": ota["published_at"]}]})
            with self.assertRaisesRegex(PIPELINE.ResourceError, "roll back"):
                PIPELINE.stage_cn_release(version_dir, ota, cn_root, later)
            (version_dir / "mobile/gif/boot.gif").write_bytes(b"broken")
            with self.assertRaisesRegex(PIPELINE.ResourceError, "GIF differs"):
                PIPELINE.stage_cn_release(version_dir, ota, cn_root, None)

    def test_rejects_stale_mobile_gif_files(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            source = self.create_source(root)
            bundle = root / "bundle"
            mobile = root / "mobile"
            PIPELINE.build_resources(source, source / "sound", bundle, mobile, "v0.0.11")
            (mobile / "gif" / "removed_expression.gif").write_bytes(b"stale")

            with self.assertRaisesRegex(PIPELINE.ResourceError, "Mobile file set"):
                PIPELINE.validate_resources(source, bundle, mobile)

    def test_rejects_wrong_gif_dimensions_before_writing_release(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            source = self.create_source(root)
            Image.new("RGB", (128, 128), "red").save(source / "gif" / "boot.gif")
            with self.assertRaisesRegex(PIPELINE.ResourceError, "device requires 206x206"):
                PIPELINE.build_resources(
                    source,
                    source / "sound",
                    root / "bundle",
                    root / "mobile",
                    "v0.0.11",
                )

    def test_action_normalization_clamps_current_hardware_head_range(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            action = Path(temporary) / "happy.json"
            action.write_text(
                json.dumps(
                    {
                        "scene_name": "Scene",
                        "frame_start": 0,
                        "frame_end": 10,
                        "fps": 10,
                        "animated_objects": [
                            {
                                "keyframe_data": [
                                    {"frame_number": 0, "active_axis": "x", "rotation_angle": 95.7},
                                    {"frame_number": 10, "active_axis": "z", "rotation_angle": 181},
                                ]
                            }
                        ],
                    }
                ),
                encoding="utf-8",
            )
            normalized, adjustments = PIPELINE.normalize_action(action)
            angles = [
                frame["rotation_angle"]
                for item in normalized["animated_objects"]
                for frame in item["keyframe_data"]
            ]
            self.assertEqual([180, 100], angles)
            self.assertEqual(2, len(adjustments))

    def test_version_sequence_starts_at_v001_and_checked_in_index_resets_to_v0010(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            index = Path(temporary) / "index.json"
            self.assertEqual("v0.0.1", PIPELINE.next_version(index))
            index.write_text(
                '{"schema_version":1,"latest":"v0.0.3","versions":["v0.0.1","v0.0.3"]}',
                encoding="utf-8",
            )
            self.assertEqual("v0.0.4", PIPELINE.next_version(index))

        checked_in = SCRIPT.parents[1] / "official" / "releases" / "index.json"
        index_data = PIPELINE.read_json(checked_in)
        major, minor, patch = max(
            PIPELINE.version_tuple(version) for version in index_data["versions"]
        )
        self.assertEqual(f"v{major}.{minor}.{patch + 1}", PIPELINE.next_version(checked_in))
        self.assertFalse((SCRIPT.parents[1] / "official" / "releases" / "v0.0.11.json").exists())
        self.assertFalse((SCRIPT.parents[1] / "official" / "desktop").exists())

    def test_checked_in_mobile_catalog_matches_source_snapshot(self) -> None:
        repository = SCRIPT.parents[1]
        mobile = repository / "official" / "mobile"
        catalog = PIPELINE.read_json(mobile / "mobile_catalog.json")
        snapshot = PIPELINE.read_json(
            repository / "official" / "source" / "feishu-snapshot.json"
        )
        PIPELINE.schema_validate(
            catalog,
            "mobile-catalog.schema.json",
            "official/mobile/mobile_catalog.json",
        )
        source_records = sorted(snapshot["records"], key=lambda item: item["order"])
        self.assertEqual(
            [(record["resource_id"], record["display_name"]) for record in source_records],
            [(item["id"], item["display_name"]) for item in catalog["expressions"]],
        )
        expected_files = {"mobile_catalog.json"}
        expected_files.update(item["preview"] for item in catalog["expressions"])
        actual_files = {
            path.relative_to(mobile).as_posix()
            for path in mobile.rglob("*")
            if path.is_file()
        }
        self.assertEqual(expected_files, actual_files)
        for item in catalog["expressions"]:
            preview = mobile / item["preview"]
            self.assertEqual(item["preview_size"], preview.stat().st_size)
            self.assertEqual(item["preview_sha256"], PIPELINE.sha256_file(preview))

    def test_animpack_v3_roundtrip_and_rejects_v2_and_predictor_flag(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            source = self.create_source(root)
            bundle = root / "bundle"
            mobile = root / "mobile"
            result = PIPELINE.build_resources(
                source, source / "sound", bundle, mobile, "v0.0.11"
            )
            self.assertEqual("animpack-v3", result["animation_format"])
            self.assertTrue(result["prefetch_stall_free_all"])
            self.assertLess(result["encoded_anim_bytes"], result["raw_anim_bytes"])
            pack_v3 = bundle / "anim" / "boot.animpack"
            header_v3, frames_v3 = PIPELINE.decode_animpack(pack_v3)
            self.assertEqual(3, header_v3["version"])
            self.assertEqual(1, len(frames_v3))
            policy = PIPELINE.load_policy()
            expected_raw = [
                PIPELINE.rgba_to_rgb565(image)
                for image, _ in PIPELINE.read_gif(source / "gif" / "boot.gif", policy)
            ]
            self.assertEqual(expected_raw, frames_v3)

            # Mutate the header version from 3 -> 2 -> legacy v2 must be rejected
            legacy_bytes = bytearray(pack_v3.read_bytes())
            legacy_bytes[4:6] = (2).to_bytes(2, "little")
            legacy_pack = root / "legacy_v2.animpack"
            legacy_pack.write_bytes(bytes(legacy_bytes))
            with self.assertRaisesRegex(PIPELINE.ResourceError, "Unsupported AnimPack header"):
                PIPELINE.decode_animpack(legacy_pack)

            # Mutate the embedded EFC1 header byte[5] to set predictor bit 0x08 -> must be rejected
            raw = bytearray(pack_v3.read_bytes())
            efc_pos = raw.index(b"EFC1")
            raw[efc_pos + 5] |= 0x08
            bad_pack = root / "bad_predictor.animpack"
            bad_pack.write_bytes(bytes(raw))
            with self.assertRaisesRegex(PIPELINE.ResourceError, "Unsupported predictor-plane EFC stream"):
                PIPELINE.decode_animpack(bad_pack)

    def test_animpack_deadband_and_duplicate_folding_preserve_duration_and_bound_error(self) -> None:
        import numpy as np

        base = np.full((16, 16, 3), 100, dtype=np.uint8)
        # +/- 1 LSB RGB565 shimmer on R/B (<= 8 in 8-bit space) collapses with (1, 2, 1)
        shimmer = base.copy()
        shimmer[:, :, 0] = 108  # +1 step in 5-bit R (100>>3=12, 108>>3=13)
        changed = base.copy()
        changed[:, :, 0] = 160  # large real motion must be preserved

        frames = [
            (Image.fromarray(base, mode="RGB").convert("RGBA"), 100),
            (Image.fromarray(shimmer, mode="RGB").convert("RGBA"), 100),
            (Image.fromarray(shimmer, mode="RGB").convert("RGBA"), 120),
            (Image.fromarray(changed, mode="RGB").convert("RGBA"), 80),
        ]
        with tempfile.TemporaryDirectory() as temporary:
            pack_lossless = Path(temporary) / "lossless.animpack"
            pack_p0 = Path(temporary) / "p0.animpack"
            stats_ll = PIPELINE.write_animpack_efc(pack_lossless, frames, fps=10)
            stats_p0 = PIPELINE.write_animpack_efc(
                pack_p0,
                frames,
                fps=10,
                deadband=(1, 2, 1),
                fold_duplicates=True,
            )
            self.assertEqual(4, stats_ll["frames"])
            self.assertEqual(2, stats_p0["frames"])
            self.assertEqual(2, stats_p0["folded_frames"])
            self.assertLessEqual(stats_p0["encoded_bytes"], stats_ll["encoded_bytes"])
            header, decoded = PIPELINE.decode_animpack(pack_p0)
            self.assertEqual(3, header["version"])
            self.assertEqual(2, len(decoded))
            self.assertEqual(PIPELINE.rgba_to_rgb565(frames[0][0]), decoded[0])
            self.assertEqual(PIPELINE.rgba_to_rgb565(frames[3][0]), decoded[1])

    def test_build_validate_and_package_with_deadband_and_duplicate_folding(self) -> None:
        import numpy as np

        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            source = self.create_source(root)
            base = np.full((206, 206, 3), 100, dtype=np.uint8)
            shimmer = base.copy()
            shimmer[:, :, 0] = 108  # +1 step in 5-bit R (collapses under deadband 1,2,1)
            changed = base.copy()
            changed[:, :, 0] = 160  # real motion (must be preserved)
            # Alternate base/shimmer so Pillow keeps all 4 frames intact in the GIF
            gif_frames = [
                Image.fromarray(base, mode="RGB"),
                Image.fromarray(shimmer, mode="RGB"),
                Image.fromarray(base, mode="RGB"),
                Image.fromarray(changed, mode="RGB"),
            ]
            durations = [100, 120, 80, 100]
            gif_frames[0].save(
                source / "gif" / "boot.gif",
                save_all=True,
                append_images=gif_frames[1:],
                duration=durations,
                loop=0,
                disposal=2,
            )

            bundle = root / "bundle"
            mobile = root / "mobile"
            # Default build uses deadband=(1,2,1), fold_duplicates=True and self-validates
            result = PIPELINE.build_resources(source, source / "sound", bundle, mobile, "v0.1.4")
            self.assertEqual(10, result["frames"])  # 8 other 1-frame GIFs + 2 folded boot frames
            manifest = PIPELINE.read_json(bundle / "resource_manifest.json")
            self.assertEqual(
                {"deadband": [1, 2, 1], "fold_duplicates": True},
                manifest["compatibility"]["animation"]["conditioning"],
            )

            # Standalone validate reads conditioning from manifest with zero extra args
            validated = PIPELINE.validate_resources(source, bundle, mobile)
            self.assertEqual(10, validated["frames"])
            _hdr, boot_frames, boot_delays = PIPELINE.decode_animpack_with_delays(
                bundle / "anim" / "boot.animpack"
            )
            self.assertEqual(2, len(boot_frames))
            self.assertEqual([300, 100], boot_delays)
            self.assertEqual(sum(durations), sum(boot_delays))

            # Explicit lossless override against a conditioned bundle must fail closed
            with self.assertRaises(PIPELINE.ResourceError):
                PIPELINE.validate_resources(
                    source, bundle, mobile, deadband=(0, 0, 0), fold_duplicates=False
                )

            # Malformed conditioning metadata must fail closed
            manifest_path = bundle / "resource_manifest.json"
            original_manifest = manifest_path.read_text(encoding="utf-8")
            for bad_conditioning in (
                {"deadband": [-1, 0, 0], "fold_duplicates": True},
                {"deadband": [1, 2], "fold_duplicates": True},
                {"deadband": [True, 2, 1], "fold_duplicates": True},
                {"deadband": [1, 2, 1], "fold_duplicates": "yes"},
            ):
                bad = json.loads(original_manifest)
                bad["compatibility"]["animation"]["conditioning"] = bad_conditioning
                PIPELINE.write_json(manifest_path, bad)
                with self.assertRaises(PIPELINE.ResourceError):
                    PIPELINE.validate_resources(source, bundle, mobile)

            # Legacy manifest without conditioning falls back to strict lossless check and rejects conditioned packs
            legacy = json.loads(original_manifest)
            legacy["compatibility"]["animation"].pop("conditioning")
            PIPELINE.write_json(manifest_path, legacy)
            with self.assertRaises(PIPELINE.ResourceError):
                PIPELINE.validate_resources(source, bundle, mobile)

            # Lossless build records (0,0,0)/False and stays compatible with legacy manifests without conditioning
            bundle_ll = root / "bundle-ll"
            mobile_ll = root / "mobile-ll"
            result_ll = PIPELINE.build_resources(
                source,
                source / "sound",
                bundle_ll,
                mobile_ll,
                "v0.1.4",
                deadband=(0, 0, 0),
                fold_duplicates=False,
            )
            self.assertEqual(12, result_ll["frames"])
            manifest_ll = PIPELINE.read_json(bundle_ll / "resource_manifest.json")
            self.assertEqual(
                {"deadband": [0, 0, 0], "fold_duplicates": False},
                manifest_ll["compatibility"]["animation"]["conditioning"],
            )
            manifest_ll["compatibility"]["animation"].pop("conditioning")
            PIPELINE.write_json(bundle_ll / "resource_manifest.json", manifest_ll)
            self.assertEqual(12, PIPELINE.validate_resources(source, bundle_ll, mobile_ll)["frames"])

            # Invalid CLI --deadband values must return clean ResourceError exit code 1 without traceback
            for bad_arg in ("abc,0,0", "1,2", "-1,0,0"):
                proc = subprocess.run(
                    [
                        sys.executable,
                        str(SCRIPT),
                        "build",
                        "--source-root",
                        str(source),
                        "--pcm-root",
                        str(source / "sound"),
                        "--bundle-root",
                        str(root / "bundle-bad"),
                        "--mobile-root",
                        str(root / "mobile-bad"),
                        "--version",
                        "v0.1.4",
                        f"--deadband={bad_arg}",
                    ],
                    capture_output=True,
                    text=True,
                )
                self.assertEqual(1, proc.returncode)
                self.assertIn("Resource pipeline failed:", proc.stderr)
                self.assertNotIn("Traceback", proc.stderr)

            # Restore valid manifest before packaging check
            manifest_path.write_text(original_manifest, encoding="utf-8")
            ota = PIPELINE.package_resources(bundle, mobile, root / "dist", "v0.1.4")
            self.assertEqual("v0.1.4", ota["version"])

    def test_animpack_v3_splits_high_entropy_gif_within_esp32_segment_cap(self) -> None:
        import numpy as np

        rng = np.random.default_rng(20261127)
        frames = []
        # 12 frames of uncompressible random RGB noise (> 1 MB total if unsplit)
        for _ in range(12):
            arr = rng.integers(0, 256, size=(206, 206, 3), dtype=np.uint8)
            frames.append((Image.fromarray(arr, mode="RGB").convert("RGBA"), 100))

        with tempfile.TemporaryDirectory() as temporary:
            pack = Path(temporary) / "noisy.animpack"
            stats = PIPELINE.write_animpack_efc(pack, frames, fps=10)
            self.assertGreater(stats["segments"], 1)
            self.assertLessEqual(stats["max_segment_bytes"], 450 * 1024)
            self.assertLessEqual(stats["max_segment_bytes"], PIPELINE.EFC_MAX_SEGMENT_BYTES)
            header, decoded = PIPELINE.decode_animpack(pack)
            self.assertEqual(3, header["version"])
            self.assertEqual(12, len(decoded))
            expected = [PIPELINE.rgba_to_rgb565(img) for img, _ in frames]
            self.assertEqual(expected, decoded)

    def test_verify_package_reads_both_regions_and_github_assets_without_repair(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            source = self.create_source(root)
            bundle, mobile, dist = root / "bundle", root / "mobile", root / "dist"
            version = "v0.1.2"
            PIPELINE.build_resources(source, source / "sound", bundle, mobile, version)
            with patch.object(PIPELINE, "verify_package", wraps=PIPELINE.verify_package) as check:
                ota = PIPELINE.package_resources(bundle, mobile, dist, version)
                check.assert_called_once_with(dist, version)
            args = ["verify-package", "--version", version, "--dist-root", str(dist)]
            run = subprocess.run(["node", str(SCRIPT.with_name("resource-pipeline.mjs")), *args],
                                 capture_output=True, text=True)
            self.assertEqual(run.returncode, 0, run.stderr)
            self.assertIn(ota["archive"]["sha256"], run.stdout)
            for target in (dist / version / "github-assets" / "anim--boot.animpack",
                           dist / "cn/WatcherRobot/sd" / version / "mobile/gif/boot.gif",
                           dist / "cn/WatcherRobot/sd" / version / "ota-manifest.json"):
                with self.subTest(target=target):
                    original = target.read_bytes()
                    target.write_bytes(b"corrupt")
                    with self.assertRaises(PIPELINE.ResourceError):
                        PIPELINE.verify_package(dist, version)
                    self.assertEqual(target.read_bytes(), b"corrupt")
                    target.write_bytes(original)
            cn_root = dist / "cn/WatcherRobot/sd" / version
            stray = cn_root / "files" / "unlisted.tmp"
            stray.write_bytes(b"unlisted")
            with self.assertRaises(PIPELINE.ResourceError):
                PIPELINE.verify_package(dist, version)
            stray.unlink()
            if sys.platform != "win32":
                copied = cn_root / "mobile/gif/boot.gif"
                copied.unlink()
                copied.symlink_to(dist / version / "mobile/gif/boot.gif")
                with self.assertRaises(PIPELINE.ResourceError):
                    PIPELINE.verify_package(dist, version)
                copied.unlink()
                copied.write_bytes((dist / version / "mobile/gif/boot.gif").read_bytes())
            extra = dist / version / "github-assets/unexpected.bin"
            extra.write_bytes(b"extra")
            with self.assertRaises(PIPELINE.ResourceError):
                PIPELINE.verify_package(dist, version)

    def test_verify_allows_only_matching_detached_manifest_copy(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root, version = Path(tmp), "v0.1.2"
            source = self.create_source(root)
            bundle, mobile, dist = root / "bundle", root / "mobile", root / "dist"
            PIPELINE.build_resources(source, source / "sound", bundle, mobile, version)
            PIPELINE.package_resources(bundle, mobile, dist, version)
            nested = dist / version / "files/resource_manifest.json.sig"
            flat = dist / version / "github-assets/resource_manifest.json.sig"
            nested.write_bytes(b"fixture")
            with self.assertRaises(PIPELINE.ResourceError):
                PIPELINE.verify_package(dist, version)
            flat.write_bytes(b"fixture")
            PIPELINE.verify_package(dist, version)
            flat.write_bytes(b"different")
            with self.assertRaises(PIPELINE.ResourceError):
                PIPELINE.verify_package(dist, version)

    def test_package_emits_verified_regional_device_files_for_incremental_ota(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            source = self.create_source(root)
            bundle = root / "bundle"
            mobile = root / "mobile"
            dist = root / "dist"
            PIPELINE.build_resources(source, source / "sound", bundle, mobile, "v0.1.2")
            global_ota = PIPELINE.package_resources(bundle, mobile, dist, "v0.1.2")

            self.assertEqual("anim--boot.animpack", PIPELINE.flat_release_asset_name("anim/boot.animpack"))
            with self.assertRaises(PIPELINE.ResourceError):
                PIPELINE.flat_release_asset_name("../escape.animpack")

            # Global manifest uses flat-double-dash release attachments + github_* aliases
            g_files = global_ota["device_files"]
            self.assertEqual("individual-files", g_files["format"])
            self.assertEqual("flat-double-dash", g_files["layout"])
            self.assertEqual(
                "https://github.com/orulink-ai/WatcheRobot_sd/releases/download/v0.1.2/",
                g_files["base_url"],
            )
            self.assertEqual(g_files["base_url"], g_files["github_base_url"])
            self.assertEqual("resource_manifest.json", g_files["manifest"]["name"])
            self.assertEqual(
                "https://github.com/orulink-ai/WatcheRobot_sd/releases/download/v0.1.2/resource_manifest.json",
                g_files["manifest"]["url"],
            )
            self.assertEqual(g_files["manifest"]["url"], g_files["manifest"]["github_url"])

            version_dir = dist / "v0.1.2"
            manifest = PIPELINE.read_json(version_dir / "files" / "resource_manifest.json")
            self.assertEqual(len(manifest["files"]), g_files["count"])
            self.assertEqual(sum(item["size"] for item in manifest["files"]), g_files["size"])
            self.assertEqual(
                PIPELINE.sha256_file(version_dir / "files" / "resource_manifest.json"),
                g_files["manifest"]["sha256"],
            )
            for item in manifest["files"]:
                nested = version_dir / "files" / item["path"]
                flat = version_dir / "github-assets" / PIPELINE.flat_release_asset_name(item["path"])
                self.assertTrue(nested.is_file(), f"missing nested {nested}")
                self.assertTrue(flat.is_file(), f"missing flat {flat}")
                self.assertEqual(item["sha256"], PIPELINE.sha256_file(flat))
            self.assertTrue((version_dir / "github-assets" / "resource_manifest.json").is_file())

            # CN manifest uses nested TOS paths and omits github_* fields
            cn_dir = dist / "cn" / "WatcherRobot" / "sd" / "v0.1.2"
            cn_ota = PIPELINE.read_json(cn_dir / "ota-manifest.json")
            c_files = cn_ota["device_files"]
            self.assertEqual("nested", c_files["layout"])
            self.assertEqual("https://download.orulink.cn/WatcherRobot/sd/v0.1.2/files/", c_files["base_url"])
            self.assertNotIn("github_base_url", c_files)
            self.assertNotIn("github_url", c_files["manifest"])
            self.assertEqual(
                "https://download.orulink.cn/WatcherRobot/sd/v0.1.2/files/resource_manifest.json",
                c_files["manifest"]["url"],
            )
            self.assertTrue((cn_dir / "files" / "anim" / "boot.animpack").is_file())
            self.assertTrue((cn_dir / "files" / "actions" / "boot.json").is_file())
            self.assertTrue((cn_dir / "files" / "sfx" / "boot.pcm").is_file())
            self.assertTrue((cn_dir / "files" / "resource_manifest.json").is_file())

            # Tampering with a scatter file causes stage_cn_release verification to fail closed
            tampered = version_dir / "files" / "anim" / "boot.animpack"
            tampered.write_bytes(b"corrupt")
            with self.assertRaises(PIPELINE.ResourceError):
                PIPELINE.stage_cn_release(version_dir, global_ota, root / "cn-fail", None)

            # Backward compatibility: legacy v4 manifest without device_files stays schema-valid
            legacy = dict(cn_ota)
            legacy.pop("device_files")
            PIPELINE.schema_validate(legacy, "ota-manifest.schema.json", "legacy-cn")


if __name__ == "__main__":
    unittest.main()
