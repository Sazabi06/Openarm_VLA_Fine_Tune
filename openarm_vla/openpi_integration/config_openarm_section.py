        model=pi0_config.Pi0Config(pi05=True, paligemma_variant="dummy", action_expert_variant="dummy"),
        data=FakeDataConfig(),
        batch_size=2,
        num_train_steps=10,
        overwrite=True,
        exp_name="debug_pi05",
        wandb_enabled=False,
    ),
    #
    # Fine-tuning OpenArm configs.
    #
    TrainConfig(
        name="pi05_openarm",
        model=pi0_config.Pi0Config(
            pi05=True,
            action_dim=16,  # 2 arms × (7 joints + 1 gripper)
            action_horizon=16,
            max_token_len=250,  # Bimanual robot needs more tokens
        ),
        data=SimpleDataConfig(
            repo_id="saurabh/openarm_pick_v6",
            assets=AssetsConfig(
                # Load norm stats from the computed assets directory
                asset_id="saurabh/openarm_pick_v6",
            ),
            data_transforms=lambda model: _transforms.Group(
                inputs=[
                    __import__("openpi.policies.openarm_policy", fromlist=["OpenArmInputs"]).OpenArmInputs(
                        model_type=ModelType.PI05
                    )
                ],
                outputs=[
                    __import__("openpi.policies.openarm_policy", fromlist=["OpenArmOutputs"]).OpenArmOutputs()
                ],
            ),
            model_transforms=ModelTransformFactory(),
            base_config=DataConfig(
                prompt_from_task=True,
                action_sequence_keys=("action",),  # Match LeRobot dataset column name
                repack_transforms=_transforms.Group(
                    inputs=[
                        _transforms.RepackTransform(
                            {
                                "head": "observation.images.head",
                                "wrist_left": "observation.images.wrist_left",
                                "wrist_right": "observation.images.wrist_right",
                                "state": "observation.state",
                                "actions": "action",
                                "prompt": "prompt",  # Pass through prompt from PromptFromLeRobotTask
                            }
                        )
                    ]
                ),
            ),
        ),
        # JAX Weight Loader (for JAX training)
        # Use FlexibleCheckpointWeightLoader to handle action_dim mismatch (base=32, openarm=16)
        weight_loader=weight_loaders.FlexibleCheckpointWeightLoader(
            "gs://openpi-assets/checkpoints/pi05_base/params"
        ),
        # PyTorch Checkpoint (for PyTorch training)
        # Set to None for JAX training, or path for PyTorch training
        pytorch_weight_path=None,
        # ═══════════════════════════════════════════════════════════════════
        # OPTIMIZED HYPERPARAMETERS for A100 80GB + 24-core CPU
        # Tuned for ~100 episode dataset (JAX training)
        # ═══════════════════════════════════════════════════════════════════
        batch_size=32,              # Reduced from 64 - JAX needs more memory than PyTorch
        num_workers=8,              # 24 CPU cores available
        num_train_steps=10_000,     # Tuned for 100 episodes (avoid overfitting)
        lr_schedule=_optimizer.CosineDecaySchedule(
            warmup_steps=500,       # ~5% of total steps
            peak_lr=2.5e-5,         # Conservative for better generalization
            decay_steps=10_000,     # Match num_train_steps
            decay_lr=2.5e-6,        # 10x lower than peak
        ),
        optimizer=_optimizer.AdamW(
            b1=0.9,
            b2=0.95,
            eps=1e-8,
            weight_decay=1e-5,      # Increased from 1e-10 for regularization
            clip_gradient_norm=1.0,
        ),
        ema_decay=0.999,            # Smooth weights for better generalization
        log_interval=100,
        save_interval=2_500,        # Save every 2.5k steps (was 1000)
        keep_period=5_000,          # Keep checkpoints every 5k (was 1500)
    ),
    #
    # Fine-tuning single-arm OpenArm config.
    #
    TrainConfig(
        name="pi05_openarm_single",
        model=pi0_config.Pi0Config(
            pi05=True,
            action_dim=8,   # 1 arm × (7 joints + 1 gripper)
            action_horizon=16,
            max_token_len=180,  # Single-arm, ~180 is sufficient
        ),
        data=SimpleDataConfig(
            repo_id="nirvana-ai/openarm_single_pick",
            assets=AssetsConfig(
                asset_id="nirvana-ai/openarm_single_pick",
            ),
            data_transforms=lambda model: _transforms.Group(
                inputs=[
                    __import__("openpi.policies.openarm_single_policy", fromlist=["OpenArmSingleInputs"]).OpenArmSingleInputs(
                        model_type=ModelType.PI05
                    )
                ],
                outputs=[
                    __import__("openpi.policies.openarm_single_policy", fromlist=["OpenArmSingleOutputs"]).OpenArmSingleOutputs()
                ],
            ),
            model_transforms=ModelTransformFactory(),
            base_config=DataConfig(
                prompt_from_task=True,
                action_sequence_keys=("action",),
                repack_transforms=_transforms.Group(
                    inputs=[
                        _transforms.RepackTransform(
                            {
                                "head_cam": "observation.images.head_cam",
                                "wrist_cam": "observation.images.wrist_cam",
                                "state": "observation.state",
                                "actions": "action",
                                "prompt": "prompt",
                            }
                        )
                    ]
                ),
            ),
        ),
        weight_loader=weight_loaders.FlexibleCheckpointWeightLoader(
            "gs://openpi-assets/checkpoints/pi05_base/params"
        ),
        pytorch_weight_path=None,
        batch_size=32,
        num_workers=8,
        num_train_steps=5_000,
        lr_schedule=_optimizer.CosineDecaySchedule(
            warmup_steps=250,
            peak_lr=2.5e-5,
            decay_steps=5_000,
            decay_lr=2.5e-6,
        ),
        optimizer=_optimizer.AdamW(
            b1=0.9,
            b2=0.95,
            eps=1e-8,
            weight_decay=1e-5,
            clip_gradient_norm=1.0,
        ),
        ema_decay=0.999,
        log_interval=100,
        save_interval=1_000,
        keep_period=5_000,
    ),
    #
    # Fine-tuning bimanual OpenArm — OUR data (16D, 3 cameras)
    #
    TrainConfig(
        name="pi05_openarm_bimanual",
        model=pi0_config.Pi0Config(
            pi05=True,
            action_dim=16,   # 2 arms × (7 joints + 1 gripper)
            action_horizon=16,
            max_token_len=250,  # Bimanual needs more tokens
        ),
        data=SimpleDataConfig(
            repo_id="nirvana-ai/openarm_bimanual_pick",
            assets=AssetsConfig(
                asset_id="nirvana-ai/openarm_bimanual_pick",
            ),
            data_transforms=lambda model: _transforms.Group(
                inputs=[
                    __import__("openpi.policies.openarm_policy", fromlist=["OpenArmInputs"]).OpenArmInputs(
                        model_type=ModelType.PI05
                    )
                ],
                outputs=[
                    __import__("openpi.policies.openarm_policy", fromlist=["OpenArmOutputs"]).OpenArmOutputs()
                ],
            ),
            model_transforms=ModelTransformFactory(),
            base_config=DataConfig(
                prompt_from_task=True,
                action_sequence_keys=("action",),
                repack_transforms=_transforms.Group(
                    inputs=[
                        _transforms.RepackTransform(
                            {
                                "head": "observation.images.head",
                                "wrist_left": "observation.images.wrist_left",
                                "wrist_right": "observation.images.wrist_right",
                                "state": "observation.state",
                                "actions": "action",
                                "prompt": "prompt",
                            }
                        )
                    ]
                ),
            ),
        ),
        weight_loader=weight_loaders.FlexibleCheckpointWeightLoader(
            "gs://openpi-assets/checkpoints/pi05_base/params"
        ),
        pytorch_weight_path=None,
        batch_size=32,
        num_workers=8,
        num_train_steps=5_000,
        lr_schedule=_optimizer.CosineDecaySchedule(
            warmup_steps=250,
            peak_lr=2.5e-5,
            decay_steps=5_000,
            decay_lr=2.5e-6,
