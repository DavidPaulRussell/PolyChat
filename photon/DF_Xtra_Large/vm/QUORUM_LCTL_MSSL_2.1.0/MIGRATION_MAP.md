# Migration Map

Each legacy suite is represented by a new MSSL semantic contract and a verified LCTL-C execution skeleton.

| ID | Legacy suite | New plane | MSSL authority | LCTL source | Canonical LCTL | Legacy files |
|---:|---|---|---|---|---|---:|
| 01 | Observer | `sense_context` | `modules/01_observer/authority/module.mssl` | `modules/01_observer/execution/module.lctlc` | `modules/01_observer/execution/module.lctl` | 9 |
| 02 | Anthology | `sense_context` | `modules/02_anthology/authority/module.mssl` | `modules/02_anthology/execution/module.lctlc` | `modules/02_anthology/execution/module.lctl` | 11 |
| 03 | Atlas | `sense_context` | `modules/03_atlas/authority/module.mssl` | `modules/03_atlas/execution/module.lctlc` | `modules/03_atlas/execution/module.lctl` | 15 |
| 04 | Compass | `intent_reasoning` | `modules/04_compass/authority/module.mssl` | `modules/04_compass/execution/module.lctlc` | `modules/04_compass/execution/module.lctl` | 8 |
| 05 | Pencil | `intent_reasoning` | `modules/05_pencil/authority/module.mssl` | `modules/05_pencil/execution/module.lctlc` | `modules/05_pencil/execution/module.lctl` | 8 |
| 06 | Pencil Sharpener | `intent_reasoning` | `modules/06_pencil_sharpener/authority/module.mssl` | `modules/06_pencil_sharpener/execution/module.lctlc` | `modules/06_pencil_sharpener/execution/module.lctl` | 6 |
| 07 | Grinder | `intent_reasoning` | `modules/07_grinder/authority/module.mssl` | `modules/07_grinder/execution/module.lctlc` | `modules/07_grinder/execution/module.lctl` | 6 |
| 08 | Tables | `data_evidence` | `modules/08_tables/authority/module.mssl` | `modules/08_tables/execution/module.lctlc` | `modules/08_tables/execution/module.lctl` | 13 |
| 09 | Funnel | `intent_reasoning` | `modules/09_funnel/authority/module.mssl` | `modules/09_funnel/execution/module.lctlc` | `modules/09_funnel/execution/module.lctl` | 3 |
| 10 | Illuminator | `intent_reasoning` | `modules/10_illuminator/authority/module.mssl` | `modules/10_illuminator/execution/module.lctlc` | `modules/10_illuminator/execution/module.lctl` | 5 |
| 11 | Cypher | `data_evidence` | `modules/11_cypher/authority/module.mssl` | `modules/11_cypher/execution/module.lctlc` | `modules/11_cypher/execution/module.lctl` | 6 |
| 12 | Filing Cabinet | `data_evidence` | `modules/12_filing_cabinet/authority/module.mssl` | `modules/12_filing_cabinet/execution/module.lctlc` | `modules/12_filing_cabinet/execution/module.lctl` | 13 |
| 13 | Chair | `security_authorization` | `modules/13_chair/authority/module.mssl` | `modules/13_chair/execution/module.lctlc` | `modules/13_chair/execution/module.lctl` | 6 |
| 14 | Plug | `interfaces_services` | `modules/14_plug/authority/module.mssl` | `modules/14_plug/execution/module.lctlc` | `modules/14_plug/execution/module.lctl` | 7 |
| 15 | Orchestrator | `orchestration` | `modules/15_orchestrator/authority/module.mssl` | `modules/15_orchestrator/execution/module.lctlc` | `modules/15_orchestrator/execution/module.lctl` | 6 |
| 16 | Perceiver | `sense_context` | `modules/16_perceiver/authority/module.mssl` | `modules/16_perceiver/execution/module.lctlc` | `modules/16_perceiver/execution/module.lctl` | 7 |
| 17 | Asset Observer | `sense_context` | `modules/17_asset_observer/authority/module.mssl` | `modules/17_asset_observer/execution/module.lctlc` | `modules/17_asset_observer/execution/module.lctl` | 7 |
| 18 | Feature Graph | `data_evidence` | `modules/18_feature_graph/authority/module.mssl` | `modules/18_feature_graph/execution/module.lctlc` | `modules/18_feature_graph/execution/module.lctl` | 13 |
| 19 | Mesh Geometry | `media_visual` | `modules/19_mesh_geometry/authority/module.mssl` | `modules/19_mesh_geometry/execution/module.lctlc` | `modules/19_mesh_geometry/execution/module.lctl` | 6 |
| 20 | Equation Operator Bank | `model_compute` | `modules/20_equation_operator_bank/authority/module.mssl` | `modules/20_equation_operator_bank/execution/module.lctlc` | `modules/20_equation_operator_bank/execution/module.lctl` | 6 |
| 21 | Scene Reconstruction | `media_visual` | `modules/21_scene_reconstruction/authority/module.mssl` | `modules/21_scene_reconstruction/execution/module.lctlc` | `modules/21_scene_reconstruction/execution/module.lctl` | 6 |
| 22 | Motion Planner | `media_visual` | `modules/22_motion_planner/authority/module.mssl` | `modules/22_motion_planner/execution/module.lctlc` | `modules/22_motion_planner/execution/module.lctl` | 6 |
| 23 | Temporal Animator | `media_visual` | `modules/23_temporal_animator/authority/module.mssl` | `modules/23_temporal_animator/execution/module.lctlc` | `modules/23_temporal_animator/execution/module.lctl` | 4 |
| 24 | C# Renderer | `media_visual` | `modules/24_csharp_renderer/authority/module.mssl` | `modules/24_csharp_renderer/execution/module.lctlc` | `modules/24_csharp_renderer/execution/module.lctl` | 4 |
| 25 | Media Export | `media_visual` | `modules/25_media_export/authority/module.mssl` | `modules/25_media_export/execution/module.lctlc` | `modules/25_media_export/execution/module.lctl` | 5 |
| 26 | Full Stack UI | `interfaces_services` | `modules/26_full_stack_ui/authority/module.mssl` | `modules/26_full_stack_ui/execution/module.lctlc` | `modules/26_full_stack_ui/execution/module.lctl` | 6 |
| 27 | deepML Worker | `model_compute` | `modules/27_deepml_worker/authority/module.mssl` | `modules/27_deepml_worker/execution/module.lctlc` | `modules/27_deepml_worker/execution/module.lctl` | 5 |
| 28 | Safety Gate | `security_authorization` | `modules/28_safety_gate/authority/module.mssl` | `modules/28_safety_gate/execution/module.lctlc` | `modules/28_safety_gate/execution/module.lctl` | 8 |
| 29 | Archive Ledger | `data_evidence` | `modules/29_archive_ledger/authority/module.mssl` | `modules/29_archive_ledger/execution/module.lctlc` | `modules/29_archive_ledger/execution/module.lctl` | 13 |
| 30 | JA Adapter | `translation_interop` | `modules/30_ja_adapter/authority/module.mssl` | `modules/30_ja_adapter/execution/module.lctlc` | `modules/30_ja_adapter/execution/module.lctl` | 7 |
| 31 | Vexxa | `translation_interop` | `modules/31_vexxa/authority/module.mssl` | `modules/31_vexxa/execution/module.lctlc` | `modules/31_vexxa/execution/module.lctl` | 7 |
| 32 | Orchestrator II | `orchestration` | `modules/32_orchestrator_ii/authority/module.mssl` | `modules/32_orchestrator_ii/execution/module.lctlc` | `modules/32_orchestrator_ii/execution/module.lctl` | 6 |
| 33 | Visual Feedback | `media_visual` | `modules/33_visual_feedback/authority/module.mssl` | `modules/33_visual_feedback/execution/module.lctlc` | `modules/33_visual_feedback/execution/module.lctl` | 7 |
| 34 | Animation VFX Workspace | `media_visual` | `modules/34_animation_vfx_workspace/authority/module.mssl` | `modules/34_animation_vfx_workspace/execution/module.lctlc` | `modules/34_animation_vfx_workspace/execution/module.lctl` | 6 |
| 35 | App Designer | `interfaces_services` | `modules/35_app_designer/authority/module.mssl` | `modules/35_app_designer/execution/module.lctlc` | `modules/35_app_designer/execution/module.lctl` | 6 |
| 36 | Visual Correction System | `media_visual` | `modules/36_visual_correction_system/authority/module.mssl` | `modules/36_visual_correction_system/execution/module.lctlc` | `modules/36_visual_correction_system/execution/module.lctl` | 7 |
| 37 | Training and Evaluation | `model_compute` | `modules/37_training_and_evaluation/authority/module.mssl` | `modules/37_training_and_evaluation/execution/module.lctlc` | `modules/37_training_and_evaluation/execution/module.lctl` | 5 |
| 38 | Preview Designer | `interfaces_services` | `modules/38_preview_designer/authority/module.mssl` | `modules/38_preview_designer/execution/module.lctlc` | `modules/38_preview_designer/execution/module.lctl` | 5 |
| 39 | Core Studio | `interfaces_services` | `modules/39_core_studio/authority/module.mssl` | `modules/39_core_studio/execution/module.lctlc` | `modules/39_core_studio/execution/module.lctl` | 15 |
| 40 | Repository Context Engine | `sense_context` | `modules/40_repository_context_engine/authority/module.mssl` | `modules/40_repository_context_engine/execution/module.lctlc` | `modules/40_repository_context_engine/execution/module.lctl` | 13 |
| 41 | Knowledge Repository | `sense_context` | `modules/41_knowledge_repository/authority/module.mssl` | `modules/41_knowledge_repository/execution/module.lctlc` | `modules/41_knowledge_repository/execution/module.lctl` | 21 |
| 42 | Transition Plane | `translation_interop` | `modules/42_transition_plane/authority/module.mssl` | `modules/42_transition_plane/execution/module.lctlc` | `modules/42_transition_plane/execution/module.lctl` | 7 |
| 43 | Release Plane | `release_delivery` | `modules/43_release_plane/authority/module.mssl` | `modules/43_release_plane/execution/module.lctlc` | `modules/43_release_plane/execution/module.lctl` | 14 |
| 44 | Capability_and~0e6c27 | `security_authorization` | `modules/44_capability~1b6c4c/authority/module.mssl` | `modules/44_capability~1b6c4c/execution/module.lctlc` | `modules/44_capability~1b6c4c/execution/module.lctl` | 10 |
| 45 | Localization_a~33c784 | `interfaces_services` | `modules/45_localizatio~7dcd7f/authority/module.mssl` | `modules/45_localizatio~7dcd7f/execution/module.lctlc` | `modules/45_localizatio~7dcd7f/execution/module.lctl` | 8 |
| 46 | Air_Gap_Certif~a41dfb | `release_delivery` | `modules/46_air_gap_cer~385ed6/authority/module.mssl` | `modules/46_air_gap_cer~385ed6/execution/module.lctlc` | `modules/46_air_gap_cer~385ed6/execution/module.lctl` | 12 |
| 47 | Chatbot | `intent_reasoning` | `modules/47_chatbot/authority/module.mssl` | `modules/47_chatbot/execution/module.lctlc` | `modules/47_chatbot/execution/module.lctl` | 7 |
| 48 | Answer_Modes_a~f43df3 | `intent_reasoning` | `modules/48_answer_mode~f601ee/authority/module.mssl` | `modules/48_answer_mode~f601ee/execution/module.lctlc` | `modules/48_answer_mode~f601ee/execution/module.lctl` | 24 |
| 49 | Action Cards | `data_evidence` | `modules/49_action_cards/authority/module.mssl` | `modules/49_action_cards/execution/module.lctlc` | `modules/49_action_cards/execution/module.lctl` | 15 |
| 50 | Diff Patch and Review | `governance_control` | `modules/50_diff_patch_and_review/authority/module.mssl` | `modules/50_diff_patch_and_review/execution/module.lctlc` | `modules/50_diff_patch_and_review/execution/module.lctl` | 7 |
| 51 | repo_mem | `sense_context` | `modules/51_repository~ff1bfc/authority/module.mssl` | `modules/51_repository~ff1bfc/execution/module.lctlc` | `modules/51_repository~ff1bfc/execution/module.lctl` | 13 |
| 52 | eval_def | `security_authorization` | `modules/52_evaluation~b95c67/authority/module.mssl` | `modules/52_evaluation~b95c67/execution/module.lctlc` | `modules/52_evaluation~b95c67/execution/module.lctl` | 8 |
| 53 | Operations Plane | `operations_recovery` | `modules/53_operations_plane/authority/module.mssl` | `modules/53_operations_plane/execution/module.lctlc` | `modules/53_operations_plane/execution/module.lctl` | 8 |
| 54 | Local_Model_Pr~8a23a2 | `model_compute` | `modules/54_local_model~8b4805/authority/module.mssl` | `modules/54_local_model~8b4805/execution/module.lctlc` | `modules/54_local_model~8b4805/execution/module.lctl` | 9 |
| 55 | Capability_Man~63be33 | `security_authorization` | `modules/55_capability~8b6bc7/authority/module.mssl` | `modules/55_capability~8b6bc7/execution/module.lctlc` | `modules/55_capability~8b6bc7/execution/module.lctl` | 5 |
| 56 | Job_Queue_Work~808e7e | `orchestration` | `modules/56_job_queue_w~c71d67/authority/module.mssl` | `modules/56_job_queue_w~c71d67/execution/module.lctlc` | `modules/56_job_queue_w~c71d67/execution/module.lctl` | 10 |
| 57 | Translation_Bu~f6d811 | `orchestration` | `modules/57_translation~81f52b/authority/module.mssl` | `modules/57_translation~81f52b/execution/module.lctlc` | `modules/57_translation~81f52b/execution/module.lctl` | 6 |
| 58 | Indexing_Stora~17af9a | `operations_recovery` | `modules/58_indexing_st~5cb053/authority/module.mssl` | `modules/58_indexing_st~5cb053/execution/module.lctlc` | `modules/58_indexing_st~5cb053/execution/module.lctl` | 14 |
| 59 | Shell | `operations_recovery` | `modules/59_shell/authority/module.mssl` | `modules/59_shell/execution/module.lctlc` | `modules/59_shell/execution/module.lctl` | 4 |
| 60 | Worker | `orchestration` | `modules/60_worker/authority/module.mssl` | `modules/60_worker/execution/module.lctlc` | `modules/60_worker/execution/module.lctl` | 7 |
| 61 | Popup Runner | `interfaces_services` | `modules/61_popup_runner/authority/module.mssl` | `modules/61_popup_runner/execution/module.lctlc` | `modules/61_popup_runner/execution/module.lctl` | 8 |
| 62 | LANDON_Integra~c96746 | `orchestration` | `modules/62_landon_inte~b086aa/authority/module.mssl` | `modules/62_landon_inte~b086aa/execution/module.lctlc` | `modules/62_landon_inte~b086aa/execution/module.lctl` | 5 |
| 63 | Sandbox and Offline Runtime | `security_authorization` | `modules/63_sandbox_and~36d6c6/authority/module.mssl` | `modules/63_sandbox_and~36d6c6/execution/module.lctlc` | `modules/63_sandbox_and~36d6c6/execution/module.lctl` | 7 |
| 64 | Training_Deskt~6e7382 | `model_compute` | `modules/64_training_de~af1f37/authority/module.mssl` | `modules/64_training_de~af1f37/execution/module.lctlc` | `modules/64_training_de~af1f37/execution/module.lctl` | 5 |
| 65 | Sandbox Engine | `security_authorization` | `modules/65_sandbox_engine/authority/module.mssl` | `modules/65_sandbox_engine/execution/module.lctlc` | `modules/65_sandbox_engine/execution/module.lctl` | 42 |
| 66 | Terminal | `interfaces_services` | `modules/66_terminal/authority/module.mssl` | `modules/66_terminal/execution/module.lctlc` | `modules/66_terminal/execution/module.lctl` | 31 |
