"""Stage 62 — валидация канонического каталога параметров и декодеров.

Только локальные JSON/fixtures и чистые функции. Никаких Modbus-запросов,
второго transport, физического оборудования или изменения production.
"""

from __future__ import annotations

import json
import os
import sys
import unittest

SERVER_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, SERVER_DIR)

from domain.extended_decoder import decode_extended  # noqa: E402
from domain.extended_register_map import (  # noqa: E402
    EXTENDED_REGISTERS,
    production_allowed_registers,
)
from domain.register_decoder import (  # noqa: E402
    decode_register,
    decode_s_dword,
    decode_u_dword,
)
from domain.register_metadata import (  # noqa: E402
    ACTIVE_POLL_REGISTERS,
    REGISTER_MAP,
)
from domain.normalizer import normalize_register  # noqa: E402
from domain.models import MeasurementQuality  # noqa: E402

CATALOG_PATH = os.path.normpath(os.path.join(
    SERVER_DIR, "..", "..", "docs", "stages", "stage62-parameter-catalog.json"
))

CONFIDENCE_LEVELS = {
    "CONFIRMED_MODEL", "CONFIRMED_FAMILY", "INDEPENDENT_SOURCE",
    "CODE_ONLY", "INFERRED", "CONFLICT", "UNKNOWN",
}
REQUIRED_FIELDS = (
    "id", "name", "category", "register_address", "register_count", "data_type",
    "signed", "byte_order", "word_order", "scale", "unit", "raw_range",
    "decoded_range", "source", "model_scope", "confidence",
    "implementation_status", "polling_status", "api_status", "android_status", "notes",
)


def load_catalog():
    with open(CATALOG_PATH, encoding="utf-8") as handle:
        return json.load(handle)


class TestCatalogSchema(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.doc = load_catalog()
        cls.by_id = {e["id"]: e for e in cls.doc["parameters"]}

    def test_canonical_document_shape(self):
        self.assertEqual(self.doc["schema_version"], 1)
        self.assertTrue(self.doc["canonical"])
        self.assertEqual(self.doc["model"], "Deye SUN-12K-SG02LP1-EU-AM3")
        self.assertEqual(self.doc["addressing_convention"],
                         "PDU register addresses (0-based), NOT 4xxxx aliases")
        self.assertEqual(set(self.doc["confidence_levels"]), CONFIDENCE_LEVELS)
        self.assertEqual(len(self.doc["parameters"]), 111)
        self.assertEqual(len(self.by_id), 111)

    def test_every_entry_has_all_required_fields(self):
        for param in self.doc["parameters"]:
            for field in REQUIRED_FIELDS:
                self.assertIn(field, param, f"{param.get('id')}: missing {field}")
            self.assertIn(param["confidence"], CONFIDENCE_LEVELS)
            self.assertIsInstance(param["signed"], bool)
            self.assertIsInstance(param["register_address"], (int, type(None)))
            if param["scale"] is not None:
                self.assertIsInstance(param["scale"], (int, float))

    def test_confidence_counts_are_explicit(self):
        counts = {}
        for param in self.doc["parameters"]:
            counts[param["confidence"]] = counts.get(param["confidence"], 0) + 1
        self.assertEqual(counts, {
            "CONFIRMED_MODEL": 5,
            "CONFIRMED_FAMILY": 29,
            "INDEPENDENT_SOURCE": 16,
            "CODE_ONLY": 9,
            "INFERRED": 1,
            "CONFLICT": 18,
            "UNKNOWN": 33,
        })

    def test_only_physically_read_registers_are_confirmed_model(self):
        confirmed = {
            e["register_address"] for e in self.doc["parameters"]
            if e["confidence"] == "CONFIRMED_MODEL"
        }
        self.assertEqual(confirmed, {183, 184, 186, 187, 188})

    def test_phantom_fields_have_no_register(self):
        for param in self.doc["parameters"]:
            if param["confidence"] == "UNKNOWN":
                self.assertIsNone(param["register_address"], param["id"])

    def test_tou_block_is_conflict_and_write_is_blocked(self):
        tou = [e for e in self.doc["parameters"]
               if e["register_address"] in range(248, 280)]
        self.assertTrue(tou)
        for param in tou:
            self.assertIn(param["confidence"], {"CONFLICT", "INDEPENDENT_SOURCE"})
            self.assertEqual(param["implementation_status"], "Not implemented")
            self.assertNotEqual(param["polling_status"], "Active")
            self.assertIn("WRITE", param["notes"])
        legacy_soc = next(e for e in tou if e["register_address"] == 256)
        self.assertIn("268", legacy_soc["notes"])
        self.assertIn("±1", legacy_soc["notes"])

    def test_code_only_write_registers_are_not_implemented(self):
        for address in (230, 232, 233):
            param = next(e for e in self.doc["parameters"]
                         if e["register_address"] == address and not e["aliases"])
            self.assertEqual(param["confidence"], "CODE_ONLY")
            self.assertIn("WRITE", param["notes"])

    def test_catalog_agrees_with_code_allowlists(self):
        self.assertEqual(set(ACTIVE_POLL_REGISTERS), {184})
        allowed = set(production_allowed_registers())
        self.assertEqual(len(allowed), 23)
        catalog_allowed = {
            e["register_address"] for e in self.doc["parameters"]
            if e["polling_status"] == "Extended (flag off)"
        }
        # 184 is Active, not Extended; the other 22 allowed addresses are listed.
        self.assertEqual(catalog_allowed, allowed - {184})
        active = [e for e in self.doc["parameters"] if e["polling_status"] == "Active"]
        self.assertEqual([e["register_address"] for e in active], [184])

    def test_ws_coverage_and_known_losses(self):
        ws = [e for e in self.doc["parameters"] if e["ws_status"] == "Available"]
        # 35 каталожных ключей + 8 energy-алиасов на те же WS-ключи.
        self.assertEqual(len(ws), 43)
        # Расчётная PV-мощность теряется в WS-пути — это зафиксированный пробел.
        self.assertEqual(self.by_id["pv.total_power"]["ws_status"], "Not available")
        self.assertEqual(self.by_id["battery.soc"]["ws_status"], "Available")
        self.assertEqual(self.by_id["grid.power"]["ws_status"], "Available")

    def test_units_distinguish_power_from_energy(self):
        self.assertEqual(self.by_id["battery.power"]["unit"], "W")
        self.assertEqual(self.by_id["battery.daily_charge_energy"]["unit"], "kWh")
        self.assertEqual(self.by_id["grid.power"]["unit"], "W")
        self.assertEqual(self.by_id["grid.daily_import_energy"]["unit"], "kWh")
        self.assertEqual(self.by_id["pv.pv1_power"]["unit"], "W")
        self.assertEqual(self.by_id["grid.frequency"]["unit"], "Hz")
        self.assertEqual(self.by_id["battery.soc"]["unit"], "%")


class TestDecoderInvariants(unittest.TestCase):
    def test_unsigned_and_signed_word(self):
        soc = normalize_register(184, 94, REGISTER_MAP[184])
        self.assertTrue(soc.ok)
        self.assertEqual(soc.normalized_value, 94.0)
        self.assertEqual(soc.unit, "%")

        current = decode_register(0xFEA1, REGISTER_MAP[191])
        self.assertTrue(current.ok)
        self.assertEqual(current.decoded_value, -351)
        self.assertAlmostEqual(current.normalized_value, -3.51, places=2)
        self.assertEqual(current.unit, "A")

    def test_candidate_scale_and_offset_are_explicit(self):
        baseline = decode_register(1410, REGISTER_MAP[90])
        candidate = decode_register(1410, REGISTER_MAP[90], use_candidate=True)
        self.assertAlmostEqual(baseline.normalized_value, 41.0, places=1)
        self.assertTrue(candidate.used_candidate)
        self.assertAlmostEqual(candidate.normalized_value, 41.0, places=1)

        power = decode_register(1915, REGISTER_MAP[190])
        candidate_power = decode_register(1915, REGISTER_MAP[190], use_candidate=True)
        self.assertEqual(power.normalized_value, 1915.0)
        self.assertAlmostEqual(candidate_power.normalized_value, 191.5, places=1)

    def test_dword_word_order_and_scale(self):
        lw_hw = decode_extended(96, [100, 1])
        self.assertTrue(lw_hw.ok)
        self.assertAlmostEqual(lw_hw.normalized, 6563.6, places=1)
        self.assertEqual(lw_hw.unit, "kWh")
        swapped = decode_u_dword(100, 1, scale=0.1, word_order="HW_LW")
        self.assertNotAlmostEqual(swapped, lw_hw.normalized, places=1)
        self.assertAlmostEqual(decode_s_dword(0, 0xFFFF, scale=1.0), -65536.0)

    def test_missing_or_invalid_data_is_never_zero(self):
        missing = decode_register(None, REGISTER_MAP[184])
        self.assertFalse(missing.ok)
        self.assertIsNone(missing.normalized_value)
        self.assertEqual(missing.quality, MeasurementQuality.UNAVAILABLE.value)

        invalid = decode_register(70000, REGISTER_MAP[184])
        self.assertFalse(invalid.ok)
        self.assertIsNone(invalid.normalized_value)

        wrong_words = decode_extended(184, [])
        self.assertFalse(wrong_words.ok)
        self.assertIsNone(wrong_words.normalized)

        unknown = decode_extended(9999, [1])
        self.assertFalse(unknown.ok)
        self.assertIsNone(unknown.normalized)

    def test_out_of_range_values_are_rejected_not_clamped(self):
        soc = decode_register(6634, REGISTER_MAP[184])
        self.assertFalse(soc.ok)
        self.assertIsNone(soc.normalized_value)
        self.assertIsNotNone(soc.error)

    def test_extended_metadata_is_in_catalog(self):
        for address, reg in EXTENDED_REGISTERS.items():
            matches = [e for e in load_catalog()["parameters"]
                       if e["register_address"] == address]
            self.assertTrue(matches, f"address {address} missing from catalog")


if __name__ == "__main__":
    unittest.main()
