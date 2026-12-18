import json
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

import generate as g  # noqa: E402


class UrlHelpersTest(unittest.TestCase):
    def test_parse_hf_https(self):
        self.assertEqual(
            g.parse_hf_file_uri(
                "https://huggingface.co/Qwen/Qwen3-8B-GGUF/resolve/main/Qwen3-8B-Q4_K_M.gguf"
            ),
            ("Qwen", "Qwen3-8B-GGUF", "Qwen3-8B-Q4_K_M.gguf", "main"),
        )

    def test_parse_hf_scheme(self):
        self.assertEqual(
            g.parse_hf_file_uri("huggingface://unsloth/Qwen3-8B-GGUF/sub/file.gguf@abc123"),
            ("unsloth", "Qwen3-8B-GGUF", "sub/file.gguf", "abc123"),
        )
        self.assertEqual(
            g.parse_hf_file_uri("huggingface://owner/repo/file.gguf"),
            ("owner", "repo", "file.gguf", "main"),
        )

    def test_parse_github_uri(self):
        self.assertEqual(
            g.parse_github_uri("github:mudler/LocalAI/gallery/qwen3.yaml@master"),
            "https://raw.githubusercontent.com/mudler/LocalAI/master/gallery/qwen3.yaml",
        )
        self.assertEqual(
            g.parse_github_uri("github://org/repo/path/file.yaml"),
            "https://raw.githubusercontent.com/org/repo/main/path/file.yaml",
        )
        self.assertIsNone(g.parse_github_uri("https://example.com/x.yaml"))

    def test_rewrite_image_ref(self):
        mirrors = {"quay.io": "quay.m.daocloud.io", "docker.io": "docker.m.daocloud.io"}
        self.assertEqual(
            g.rewrite_image_ref("oci://quay.io/go-skynet/local-ai-backends:tag", mirrors),
            ("oci://quay.m.daocloud.io/go-skynet/local-ai-backends:tag", True),
        )
        self.assertEqual(
            g.rewrite_image_ref("localai/localai-backends:tag", mirrors),
            ("oci://docker.m.daocloud.io/localai/localai-backends:tag", True),
        )
        # A scheme-less backend URI must gain oci:// or LocalAI's downloader
        # treats the mirror host as an HTTP URL and fails.
        self.assertEqual(
            g.rewrite_image_ref("quay.io/go-skynet/local-ai-backends:tag", mirrors),
            ("oci://quay.m.daocloud.io/go-skynet/local-ai-backends:tag", True),
        )
        self.assertEqual(
            g.rewrite_image_ref("ghcr.io/x/y:z", mirrors), ("ghcr.io/x/y:z", False)
        )

    def test_allowlist_matching(self):
        allow = g.Allowlist(
            [
                "# comment",
                "docker.io/localai/localai",
                "docker.io/*",
                "quay.io/go-skynet/local-ai-backends",
                "quay.io/someorg/**",
            ]
        )
        self.assertTrue(allow.allows("docker.io/localai/localai"))
        self.assertTrue(allow.allows("docker.io/busybox"))
        # `*` does not cross a slash
        self.assertFalse(allow.allows("docker.io/localai/localai-backends"))
        self.assertTrue(allow.allows("quay.io/go-skynet/local-ai-backends"))
        self.assertFalse(allow.allows("quay.io/go-skynet/local-ai-addons"))
        self.assertTrue(allow.allows("quay.io/someorg/a/b/c"))

    def test_image_repo_for_allowlist(self):
        self.assertEqual(
            g.image_repo_for_allowlist("quay.io/go-skynet/local-ai-backends:latest-cpu-x"),
            "quay.io/go-skynet/local-ai-backends",
        )
        self.assertEqual(
            g.image_repo_for_allowlist("oci://localai/localai-backends:tag"),
            "docker.io/localai/localai-backends",
        )
        self.assertEqual(
            g.image_repo_for_allowlist("docker.io/localai/localai@sha256:" + "0" * 64),
            "docker.io/localai/localai",
        )

    def test_rewrite_respects_allowlist(self):
        mirrors = {"quay.io": "quay.m.daocloud.io", "docker.io": "docker.m.daocloud.io"}
        allow = g.Allowlist(["quay.io/go-skynet/local-ai-backends"])
        ref = "quay.io/go-skynet/local-ai-backends:latest-cpu-x"
        self.assertEqual(
            g.rewrite_image_ref(ref, mirrors, allow),
            ("oci://quay.m.daocloud.io/go-skynet/local-ai-backends:latest-cpu-x", True),
        )
        denied = "localai/localai-backends:latest-cpu-x"
        self.assertEqual(g.rewrite_image_ref(denied, mirrors, allow), (denied, False))
        # An empty allowlist (e.g. fetch failure) rewrites nothing.
        empty = g.Allowlist([])
        self.assertEqual(g.rewrite_image_ref(ref, mirrors, empty), (ref, False))

    def test_transform_backend_counts_not_allowlisted(self):
        mirrors = {"quay.io": "quay.m.daocloud.io", "docker.io": "docker.m.daocloud.io"}
        allow = g.Allowlist(["quay.io/go-skynet/local-ai-backends"])
        gallery = [
            {
                "name": "cpu-x",
                "uri": "quay.io/go-skynet/local-ai-backends:latest-cpu-x",
                "mirrors": ["localai/localai-backends:latest-cpu-x"],
            }
        ]
        out, stats = g.transform_backend_index(
            gallery, library=False, registry_mirrors=mirrors, allowlist=allow
        )
        self.assertEqual(out[0]["uri"], "oci://quay.m.daocloud.io/go-skynet/local-ai-backends:latest-cpu-x")
        self.assertEqual(out[0]["mirrors"], ["localai/localai-backends:latest-cpu-x"])
        self.assertEqual(stats["oci_rewritten"], 1)
        self.assertEqual(stats["oci_not_allowlisted"], 1)

    def test_transform_file_uri(self):
        sha = "a" * 64
        stats = {
            "files_modelscope": 0,
            "files_hf_mirror": 0,
            "files_github_proxied": 0,
        }
        ms = {("Qwen", "Qwen3-8B", "m.gguf", sha): "https://modelscope.cn/models/Qwen/Qwen3-8B/resolve/rev/m.gguf"}
        proxies = ["https://fastgit.cc/"]
        hf_uri = "https://huggingface.co/Qwen/Qwen3-8B/resolve/main/m.gguf"
        self.assertEqual(
            g.transform_file_uri(
                hf_uri, sha, modelscope_lookup=ms, proxies=proxies, hf_mirror="https://hf-mirror.com", stats=stats
            ),
            ms[("Qwen", "Qwen3-8B", "m.gguf", sha)],
        )
        self.assertEqual(
            g.transform_file_uri(
                hf_uri, "b" * 64, modelscope_lookup=ms, proxies=proxies, hf_mirror="https://hf-mirror.com", stats=stats
            ),
            "https://hf-mirror.com/Qwen/Qwen3-8B/resolve/main/m.gguf",
        )
        self.assertEqual(
            g.transform_file_uri(
                "huggingface://unsloth/Qwen3-8B-GGUF/sub/f.gguf",
                "c" * 64,
                modelscope_lookup={},
                proxies=proxies,
                hf_mirror="https://hf-mirror.com",
                stats=stats,
            ),
            "https://hf-mirror.com/unsloth/Qwen3-8B-GGUF/resolve/main/sub/f.gguf",
        )
        self.assertEqual(
            g.transform_file_uri(
                "https://github.com/rhasspy/piper/releases/download/v1.2/voice.tar.gz",
                "d" * 64,
                modelscope_lookup={},
                proxies=proxies,
                hf_mirror="https://hf-mirror.com",
                stats=stats,
            ),
            "https://fastgit.cc/https://github.com/rhasspy/piper/releases/download/v1.2/voice.tar.gz",
        )
        self.assertEqual(
            g.transform_file_uri(
                "https://qianwen-res.oss-cn-beijing.aliyuncs.com/a.bin",
                "e" * 64,
                modelscope_lookup={},
                proxies=proxies,
                hf_mirror="https://hf-mirror.com",
                stats=stats,
            ),
            "https://qianwen-res.oss-cn-beijing.aliyuncs.com/a.bin",
        )
        self.assertEqual(stats["files_modelscope"], 1)
        self.assertEqual(stats["files_hf_mirror"], 2)
        self.assertEqual(stats["files_github_proxied"], 1)


class ConfigInlineTest(unittest.TestCase):
    def test_classify_stub(self):
        self.assertEqual(
            g.classify_model_config({"name": "virtual", "description": "x", "license": "N/A"}),
            {"kind": "stub"},
        )

    def test_classify_config(self):
        outer = {"name": "qwen3", "config_file": "backend: llama-cpp\ncontext_size: 8192\n"}
        self.assertEqual(
            g.classify_model_config(outer),
            {"kind": "config", "config": {"backend": "llama-cpp", "context_size": 8192}},
        )

    def test_classify_unknown(self):
        self.assertIsNone(g.classify_model_config({"name": "x", "parameters": {"model": "y"}}))
        self.assertIsNone(g.classify_model_config({"config_file": "not: [valid"}))
        self.assertIsNone(g.classify_model_config(["not", "a", "map"]))

    def test_transform_gallery_entry(self):
        sha = "f" * 64
        entries = [
            {
                "name": "m1",
                "url": "github:mudler/LocalAI/gallery/virtual.yaml@master",
                "files": [
                    {
                        "filename": "m.gguf",
                        "sha256": sha,
                        "uri": "https://huggingface.co/Qwen/Qwen3-8B/resolve/main/m.gguf",
                    }
                ],
            },
            {
                "name": "m2",
                "url": "github:mudler/LocalAI/gallery/qwen3.yaml@master",
                "overrides": {"context_size": 4096},
            },
            {
                "name": "m3",
                "url": "github:mudler/LocalAI/gallery/command-r.yaml@master",
            },
        ]
        lookup = {
            "github:mudler/LocalAI/gallery/virtual.yaml@master": {"kind": "stub"},
            "github:mudler/LocalAI/gallery/qwen3.yaml@master": {
                "kind": "config",
                "config": {"backend": "llama-cpp"},
            },
            "github:mudler/LocalAI/gallery/command-r.yaml@master": {
                "kind": "proxy",
                "url": "https://fastgit.cc/https://raw.githubusercontent.com/mudler/LocalAI/master/gallery/command-r.yaml",
            },
        }
        out, stats = g.transform_models_index(
            entries,
            library=False,
            config_lookup=lookup,
            modelscope_lookup={},
            proxies=["https://fastgit.cc/"],
            hf_mirror="https://hf-mirror.com",
            inline_configs=True,
        )
        self.assertNotIn("url", out[0])
        self.assertEqual(out[0]["files"][0]["uri"], "https://hf-mirror.com/Qwen/Qwen3-8B/resolve/main/m.gguf")
        self.assertEqual(out[1]["config_file"], {"backend": "llama-cpp"})
        self.assertEqual(out[1]["overrides"], {"context_size": 4096})
        self.assertNotIn("url", out[1])
        self.assertTrue(out[2]["url"].startswith("https://fastgit.cc/"))
        self.assertEqual(stats["config_stub_dropped"], 1)
        self.assertEqual(stats["config_inlined"], 1)
        self.assertEqual(stats["config_proxied"], 1)

    def test_transform_library_entry(self):
        entries = [
            {
                "kind": "model",
                "id": "m1",
                "model": {
                    "url": "github:mudler/LocalAI/gallery/qwen3.yaml@master",
                    "files": [
                        {
                            "filename": "m.gguf",
                            "sha256": "a" * 64,
                            "uri": "https://huggingface.co/o/r/resolve/main/m.gguf",
                        }
                    ],
                },
            }
        ]
        lookup = {
            "github:mudler/LocalAI/gallery/qwen3.yaml@master": {
                "kind": "config",
                "config": {"backend": "llama-cpp"},
            }
        }
        out, _ = g.transform_models_index(
            entries,
            library=True,
            config_lookup=lookup,
            modelscope_lookup={},
            proxies=[],
            hf_mirror="https://hf-mirror.com",
            inline_configs=True,
        )
        self.assertEqual(out[0]["model"]["configFile"], {"backend": "llama-cpp"})
        self.assertNotIn("url", out[0]["model"])
        self.assertEqual(
            out[0]["model"]["files"][0]["uri"],
            "https://hf-mirror.com/o/r/resolve/main/m.gguf",
        )

    def test_transform_backends_and_addons(self):
        mirrors = {"quay.io": "quay.m.daocloud.io"}
        gallery = [
            {
                "name": "cpu-x",
                "uri": "quay.io/go-skynet/local-ai-backends:latest-cpu-x",
                "mirrors": ["localai/localai-backends:latest-cpu-x"],
            }
        ]
        out, stats = g.transform_backend_index(gallery, library=False, registry_mirrors=mirrors)
        self.assertEqual(out[0]["uri"], "oci://quay.m.daocloud.io/go-skynet/local-ai-backends:latest-cpu-x")
        self.assertEqual(out[0]["mirrors"], ["localai/localai-backends:latest-cpu-x"])
        self.assertEqual(stats["oci_rewritten"], 1)

        library = [
            {
                "kind": "backend",
                "id": "cpu-x",
                "artifact": "oci://quay.io/go-skynet/local-ai-backends:latest-cpu-x",
                "mirrors": ["oci://localai/localai-backends:latest-cpu-x"],
                "digest": "sha256:" + "0" * 64,
            }
        ]
        out, stats = g.transform_backend_index(library, library=True, registry_mirrors=mirrors)
        self.assertEqual(out[0]["artifact"], "oci://quay.m.daocloud.io/go-skynet/local-ai-backends:latest-cpu-x")
        self.assertEqual(out[0]["mirrors"], ["oci://localai/localai-backends:latest-cpu-x"])
        self.assertEqual(out[0]["digest"], "sha256:" + "0" * 64)

        addons = [
            {
                "id": "calendar",
                "artifact": "oci://quay.io/go-skynet/local-ai-addons:calendar-5.2.0",
                "digest": "sha256:" + "1" * 64,
            }
        ]
        out, stats = g.transform_addons_index(addons, registry_mirrors=mirrors)
        self.assertEqual(out[0]["artifact"], "oci://quay.m.daocloud.io/go-skynet/local-ai-addons:calendar-5.2.0")
        self.assertEqual(out[0]["digest"], "sha256:" + "1" * 64)


class YamlRoundTripTest(unittest.TestCase):
    def test_roundtrip_keeps_strings_and_blocks(self):
        data = g.loads_yaml(
            "name: on\nflag: true\nnote: |\n  line1\n  line2\ntags:\n- 中文\n- off\n"
        )
        self.assertEqual(data["name"], "on")
        self.assertIs(data["flag"], True)
        self.assertEqual(data["tags"], ["中文", "off"])
        text = g.dump_yaml(data)
        again = g.loads_yaml(text)
        self.assertEqual(again, data)
        self.assertIn("note: |", text)


class FakeModelScope(g.ModelScopeResolver):
    """ModelScopeResolver with canned API answers."""

    def __init__(self, tmp: Path, *, repos=None, search=None):
        cfg = g.deep_merge(g.DEFAULT_CONFIG_DATA, {"modelscope": {"workers": 2}})
        super().__init__(cfg, tmp / "matches.json", tmp / "repos.json", log=lambda *a, **k: None)
        self.fake_repos = repos or {}
        self.fake_search = search or {}

    def _request_json(self, url, *, method="GET", body=None):
        self.request_count += 1
        if url.endswith("/api/v1/dolphin/models"):
            name = (body or {}).get("Name")
            models = [{"Path": p, "Name": n} for p, n in self.fake_search.get(name, [])]
            return {"Code": 200, "Data": {"Model": {"Models": models}}}
        # /api/v1/models/{owner}/{repo}/repo/files?Revision=...
        path = url.split("/api/v1/models/", 1)[1]
        owner, rest = path.split("/", 1)
        repo = rest.split("/", 1)[0]
        key = f"{owner}/{repo}"
        files = self.fake_repos.get(key)
        if files is None:
            raise g.FetchError(f"HTTP 404 for {url}")
        return {
            "Code": 200,
            "Data": {
                "Files": [
                    {"Path": p, "Sha256": sha, "Revision": rev, "Size": size, "Type": "blob"}
                    for p, (sha, rev, size) in files.items()
                ]
            },
        }


class ModelScopeResolverTest(unittest.TestCase):
    def test_match_prefers_same_path_and_falls_back_to_sha(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            tmp = Path(tmpdir)
            sha_a = "a" * 64
            sha_b = "b" * 64
            resolver = FakeModelScope(
                tmp,
                repos={
                    "Qwen/Qwen3-8B-GGUF": {
                        "Qwen3-8B-Q4.gguf": (sha_a, "rev1", 10),
                        "renamed.gguf": (sha_b, "rev2", 20),
                    }
                },
            )
            needed = {
                "Qwen/Qwen3-8B-GGUF": {
                    ("Qwen3-8B-Q4.gguf", sha_a),
                    ("orig-name.gguf", sha_b),
                    ("missing.gguf", "c" * 64),
                }
            }
            result = resolver.resolve(needed)
            self.assertEqual(
                result[("Qwen", "Qwen3-8B-GGUF", "Qwen3-8B-Q4.gguf", sha_a)],
                "https://modelscope.cn/models/Qwen/Qwen3-8B-GGUF/resolve/rev1/Qwen3-8B-Q4.gguf",
            )
            self.assertEqual(
                result[("Qwen", "Qwen3-8B-GGUF", "orig-name.gguf", sha_b)],
                "https://modelscope.cn/models/Qwen/Qwen3-8B-GGUF/resolve/rev2/renamed.gguf",
            )
            self.assertNotIn(("Qwen", "Qwen3-8B-GGUF", "missing.gguf", "c" * 64), result)

            # Second run uses the cache: no further HTTP requests.
            resolver.save()
            requests_before = resolver.request_count
            resolver2 = FakeModelScope(
                tmp,
                repos={"Qwen/Qwen3-8B-GGUF": {"Qwen3-8B-Q4.gguf": (sha_a, "rev1", 10)}},
            )
            result2 = resolver2.resolve(needed)
            self.assertEqual(resolver2.request_count, 0)
            self.assertEqual(result2, result)

    def test_search_fallback_when_same_id_missing(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            tmp = Path(tmpdir)
            sha = "d" * 64
            resolver = FakeModelScope(
                tmp,
                repos={"AI-ModelScope/some-gguf": {"f.gguf": (sha, "rev9", 1)}},
                search={"some-gguf": [("AI-ModelScope", "some-gguf"), ("Other", "unrelated")]},
            )
            needed = {"Org/some-gguf": {("f.gguf", sha)}}
            result = resolver.resolve(needed)
            self.assertEqual(
                result[("Org", "some-gguf", "f.gguf", sha)],
                "https://modelscope.cn/models/AI-ModelScope/some-gguf/resolve/rev9/f.gguf",
            )


class ApplySourcesTest(unittest.TestCase):
    def test_detect_format(self):
        sys.path.insert(0, str(ROOT / "scripts"))
        import apply_sources as a

        self.assertEqual(a.detect_format({}, "auto"), "gallery")
        self.assertEqual(a.detect_format({"official-models": {"enabled": True}}, "auto"), "library")
        self.assertEqual(a.detect_format({"localai-cn-models-library": {"enabled": True}}, "auto"), "library")
        self.assertEqual(a.detect_format({"official-models": {"enabled": True}}, "gallery"), "gallery")

    def test_choose_sources_keeps_backends_gallery(self):
        import apply_sources as a

        meta = {
            "sources": {
                "models": {"kind": "model", "id": "localai-cn-models"},
                "modelsLibrary": {"kind": "model", "id": "localai-cn-models-library"},
                "backends": {"kind": "backend", "id": "localai-cn-backends"},
                "backendsLibrary": {"kind": "backend", "id": "localai-cn-backends-library"},
                "addons": {"kind": "addon", "id": "localai-cn-addons"},
            }
        }
        gallery = [s["id"] for s in a.choose_sources(meta, "gallery", False)]
        self.assertEqual(gallery, ["localai-cn-models", "localai-cn-backends", "localai-cn-addons"])
        library = [s["id"] for s in a.choose_sources(meta, "library", False)]
        self.assertEqual(library, ["localai-cn-models-library", "localai-cn-backends", "localai-cn-addons"])
        kept = [s["id"] for s in a.choose_sources(meta, "gallery", True)]
        self.assertEqual(kept, ["localai-cn-models", "localai-cn-backends"])


class PluginMarketplaceTest(unittest.TestCase):
    def test_transform_plugin_sources(self):
        data = {
            "name": "localai",
            "plugins": [
                {
                    "name": "localai",
                    "source": {
                        "source": "git-subdir",
                        "url": "https://github.com/mudler/LocalAI.git",
                        "path": "plugins/localai",
                        "sha": "a" * 40,
                    },
                },
                {
                    "name": "frontend-design",
                    "source": {
                        "source": "git-subdir",
                        "url": "https://github.com/anthropics/claude-plugins-official.git",
                        "path": "plugins/frontend-design",
                        "sha": "b" * 40,
                    },
                },
            ],
        }
        out, stats = g.transform_plugin_marketplace(
            data, proxies=["https://fastgit.cc/", "https://gh-proxy.com/"]
        )
        self.assertEqual(stats, {"entries": 2, "sources_proxied": 2})
        self.assertEqual(
            out["plugins"][0]["source"]["url"],
            "https://fastgit.cc/https://github.com/mudler/LocalAI.git",
        )
        self.assertEqual(out["plugins"][0]["source"]["sha"], "a" * 40)
        self.assertEqual(out["plugins"][0]["source"]["path"], "plugins/localai")
        # Input is not mutated.
        self.assertEqual(
            data["plugins"][0]["source"]["url"], "https://github.com/mudler/LocalAI.git"
        )


if __name__ == "__main__":
    unittest.main()
