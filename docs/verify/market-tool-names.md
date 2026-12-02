# 市场工具公开名称验证
2026-12-02。修改涉及 importer.py、app.py 与 test_managed_headers_fastmcp4.py。
compileall、git diff --check 与 5 个 publication 用例通过。当前依赖源未提供 FastMCP 4.2.6，含 httpx2 的回归测试未能加载；需在项目依赖齐备后重跑。市场生命周期、无效请求和白泽注册三个集成场景均未运行，当前无运行中的测试服务。以下是 unittest discover 的逐项结果。
test_bad_remote_document_does_not_fall_back (test_config.ConfigTests.test_bad_remote_document_does_not_fall_back) ... ok
test_config_file_is_loaded (test_config.ConfigTests.test_config_file_is_loaded) ... ok
test_data_id_from_environment (test_config.ConfigTests.test_data_id_from_environment) ... ok
test_invalid_yaml_file_fails (test_config.ConfigTests.test_invalid_yaml_file_fails) ... ok
test_local_database_fields (test_config.ConfigTests.test_local_database_fields) ... ok
test_local_file_values (test_config.ConfigTests.test_local_file_values) ... ok
test_managed_header_secrets_from_nacos_and_validation (test_config.ConfigTests.test_managed_header_secrets_from_nacos_and_validation) ... ok
test_missing_file_fails (test_config.ConfigTests.test_missing_file_fails) ... ok
test_missing_values_fail (test_config.ConfigTests.test_missing_values_fail) ... ok
test_nacos_maps_remote_sections (test_config.ConfigTests.test_nacos_maps_remote_sections) ... ok
test_repository_config_keeps_secrets_in_nacos (test_config.ConfigTests.test_repository_config_keeps_secrets_in_nacos) ... ok
test_body (test_core.CoreTests.test_body) ... ok
test_chat (test_core.CoreTests.test_chat) ... ok
test_failures (test_core.CoreTests.test_failures) ... ok
test_legacy_route (test_core.CoreTests.test_legacy_route) ... ok
test_loopback_detection (test_core.CoreTests.test_loopback_detection) ... ok
test_ref_rejected (test_core.CoreTests.test_ref_rejected) ... ok
test_reload (test_core.CoreTests.test_reload) ... ok
test_route (test_core.CoreTests.test_route) ... ok
test_workflow (test_core.CoreTests.test_workflow) ... ok
test_publish_bind_discover_revoke (test_database_roundtrip.DatabaseRoundtrip.test_publish_bind_discover_revoke) ... skipped 'requires testing.database_roundtrip: true in config.yaml and a reachable disposable database'
test_generated_tool_calls_upstream (test_fastmcp_live.IntegrationTests.test_generated_tool_calls_upstream) ... skipped 'requires FastMCP 4.2.6 + httpx2'
test_managed_header_through_market_endpoint (test_fastmcp_live.LiveHttpTests.test_managed_header_through_market_endpoint) ... skipped 'requires FastMCP 4.2.6 + httpx2'
test_mcp_apps_initialize_while_a_proxy_intercepts_loopback (test_fastmcp_live.LiveHttpTests.test_mcp_apps_initialize_while_a_proxy_intercepts_loopback) ... skipped 'requires FastMCP 4.2.6 + httpx2'
test_listing_failure_is_logged_with_its_leaf_traceback (test_fastmcp_live.RequestScopedProviderTests.test_listing_failure_is_logged_with_its_leaf_traceback) ... skipped 'requires FastMCP 4.2.6 + httpx2'
test_loopback_upstream_client_ignores_environment_proxy (test_fastmcp_live.RequestScopedProviderTests.test_loopback_upstream_client_ignores_environment_proxy) ... skipped 'requires FastMCP 4.2.6 + httpx2'
test_startup_does_not_list_request_scoped_tools (test_fastmcp_live.RequestScopedProviderTests.test_startup_does_not_list_request_scoped_tools) ... skipped 'requires FastMCP 4.2.6 + httpx2'
test_logging (unittest.loader._FailedTest.test_logging) ... ERROR
test_managed_headers_fastmcp4 (unittest.loader._FailedTest.test_managed_headers_fastmcp4) ... ERROR
test_internal_imports_resolve_in_archive (test_management_contract.ManagementContractTests.test_internal_imports_resolve_in_archive) ... ok
test_route_inventory (test_management_contract.ManagementContractTests.test_route_inventory) ... ok
test_archive_keeps_repository_line_endings (test_pack.PackTests.test_archive_keeps_repository_line_endings) ... ok
test_clean_tree_output_and_report (test_pack.PackTests.test_clean_tree_output_and_report) ... ok
test_fails_clearly_outside_a_repository_or_without_commits (test_pack.PackTests.test_fails_clearly_outside_a_repository_or_without_commits) ... ok
test_packs_tracked_working_tree_only (test_pack.PackTests.test_packs_tracked_working_tree_only) ... ok
test_rev_archives_the_commit_only (test_pack.PackTests.test_rev_archives_the_commit_only) ... ok
test_baize_schema (test_publication.PublicationTests.test_baize_schema) ... ok
test_direct_call_requires_current_endpoint_binding (test_publication.PublicationTests.test_direct_call_requires_current_endpoint_binding) ... ok
test_duplicate (test_publication.PublicationTests.test_duplicate) ... ok
test_split (test_publication.PublicationTests.test_split) ... ok
test_unpublish_even_with_cached_tool (test_publication.PublicationTests.test_unpublish_even_with_cached_tool) ... ok

======================================================================
ERROR: test_logging (unittest.loader._FailedTest.test_logging)
----------------------------------------------------------------------
ImportError: Failed to import test module: test_logging
Traceback (most recent call last):
  File "/opt/codex/runtimes/codex-primary-runtime/dependencies/python/lib/python3.12/unittest/loader.py", line 396, in _find_test_path
    module = self._get_module_from_name(name)
             ^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^
  File "/opt/codex/runtimes/codex-primary-runtime/dependencies/python/lib/python3.12/unittest/loader.py", line 339, in _get_module_from_name
    __import__(name)
  File "/workspace/scratch/8271e451dd34/baize/tests/test_logging.py", line 10, in <module>
    from src.utils.request_diagnostics import MAX_BODY_BYTES, RequestDiagnostics
  File "/workspace/scratch/8271e451dd34/baize/src/utils/request_diagnostics.py", line 15, in <module>
    from src.utils.common_logger import logger
  File "/workspace/scratch/8271e451dd34/baize/src/utils/common_logger.py", line 11, in <module>
    from loguru import logger
ModuleNotFoundError: No module named 'loguru'


======================================================================
ERROR: test_managed_headers_fastmcp4 (unittest.loader._FailedTest.test_managed_headers_fastmcp4)
----------------------------------------------------------------------
ImportError: Failed to import test module: test_managed_headers_fastmcp4
Traceback (most recent call last):
  File "/opt/codex/runtimes/codex-primary-runtime/dependencies/python/lib/python3.12/unittest/loader.py", line 396, in _find_test_path
    module = self._get_module_from_name(name)
             ^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^
  File "/opt/codex/runtimes/codex-primary-runtime/dependencies/python/lib/python3.12/unittest/loader.py", line 339, in _get_module_from_name
    __import__(name)
  File "/workspace/scratch/8271e451dd34/baize/tests/test_managed_headers_fastmcp4.py", line 4, in <module>
    import httpx2
ModuleNotFoundError: No module named 'httpx2'


----------------------------------------------------------------------
Ran 41 tests in 0.293s

FAILED (errors=2, skipped=7)
