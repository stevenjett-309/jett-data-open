"""Exercise the native bindings without accessing user credentials or a model."""
import ctypes as c
import sys
import traceback
import unittest
from unittest.mock import Mock, patch

from src import analytics_keys as keys


class KeyTests(unittest.TestCase):
    def test_capability_check_does_not_query_credentials(self):
        with patch.object(keys, "_backend") as backend:
            self.assertTrue(keys.available())
            backend.return_value.perform.assert_not_called()
            backend.side_effect = OSError()
            self.assertFalse(keys.available())
            for method in (keys.load, keys.remove, lambda p: keys.store(p, "sample")):
                with self.assertRaisesRegex(ValueError, "系统凭据"):
                    method("gemini")

    def test_reject_invalid_keys_or_arbitrary_account_names_before_access(self):
        with patch.object(keys, "_backend") as backend:
            for key in (None, "", "x" * 2049, "ab c", "abc\r\n", "é", "\t", "a\x00b"):
                with self.assertRaisesRegex(ValueError, "格式"):
                    keys.store("qwen-cn", key)
            for provider in ("arbitrary", None, "", "gemini\x00", "qwen", ["gemini"]):
                with self.assertRaisesRegex(ValueError, "服务商"):
                    keys.load(provider)
            backend.assert_not_called()

    def test_vault_errors_and_malformed_values_are_sanitized(self):
        with patch.object(keys, "_backend") as backend:
            backend.return_value.perform.side_effect = [
                RuntimeError("secret-data"), b"secret-data\r", b"secret-data\xff"]
            for _ in range(3):
                try:
                    keys.load("qwen-intl")
                except ValueError:
                    self.assertNotIn("secret-data", traceback.format_exc())
                else:
                    self.fail("Unusable credential accepted")

    def test_windows_local_nonroaming_credentials_are_scoped_and_freed(self):
        api = keys._Windows.__new__(keys._Windows)
        saved = {}
        buffers = []

        def write(pointer, flags):
            item = c.cast(pointer, c.POINTER(keys._Credential)).contents
            self.assertEqual((item.Type, item.Persist, flags), (1, 2, 0))
            self.assertEqual(item.TargetName, keys._SERVICE + "/" + item.UserName)
            saved[item.TargetName] = c.string_at(item.CredentialBlob, item.CredentialBlobSize)
            return 1

        def read(target, kind, flags, output):
            self.assertEqual((kind, flags), (1, 0))
            if target not in saved:
                return 0
            data = saved[target]
            buf = c.create_string_buffer(data)
            item = keys._Credential(CredentialBlobSize=len(data), CredentialBlob=c.addressof(buf))
            buffers.append((item, buf))
            c.cast(output, c.POINTER(c.POINTER(keys._Credential)))[0] = c.pointer(item)
            return 1

        api.write, api.read = write, read
        api.delete = lambda target, kind, flags: saved.pop(target, None) is not None
        api.error, api.free = Mock(return_value=1168), Mock()
        with patch.object(keys, "_backend", return_value=api):
            self.assertIsNone(keys.load("gemini"))
            keys.store("qwen-cn", "domestic")
            keys.store("qwen-intl", "international")
            keys.store("qwen-cn", "updated")
            self.assertEqual(keys.load("qwen-cn"), "updated")
            keys.remove("qwen-cn")
            keys.remove("qwen-cn")
            self.assertIsNone(keys.load("qwen-cn"))
            self.assertEqual(keys.load("qwen-intl"), "international")
            saved[keys._SERVICE + "/gemini"] = b""
            with self.assertRaises(ValueError):
                keys.load("gemini")
            self.assertEqual(api.free.call_count, 3)
            api.error.return_value = 5
            with self.assertRaises(ValueError):
                keys.load("qwen-cn")
            with self.assertRaises(ValueError):
                keys.remove("qwen-cn")

    @unittest.skipUnless(sys.platform == "darwin", "CoreFoundation available on macOS")
    def test_mac_status_codes_and_real_cf_data_with_mocked_vault_calls(self):
        api = keys._Mac()
        # Build actual CF dictionaries, but substitute every SecItem operation.
        api.add = Mock(side_effect=[0, -25299, -25299, -25300])
        api.update = Mock(side_effect=[0, -25293])
        api.delete = Mock(side_effect=[0, -25300, -25293])
        api.copy = Mock(side_effect=[-25300, -25293])

        with patch.object(keys, "_backend", return_value=api):
            keys.store("gemini", "test-a")
            api.update.assert_not_called()
            keys.store("gemini", "test-b")
            with self.assertRaises(ValueError):
                keys.store("gemini", "test-c")
            with self.assertRaises(ValueError):
                keys.store("gemini", "test-d")
            self.assertEqual(api.update.call_count, 2)
            api.delete.assert_not_called()
            api.copy.assert_not_called()
            self.assertIsNone(keys.load("gemini"))
            with self.assertRaises(ValueError):
                keys.load("gemini")
            keys.remove("gemini")
            keys.remove("gemini")
            with self.assertRaises(ValueError):
                keys.remove("gemini")

            def copy(query, output):
                c.cast(output, c.POINTER(c.c_void_p))[0] = api.data(None, b"test-b", 6)
                return 0

            api.copy = copy
            self.assertEqual(keys.load("gemini"), "test-b")
