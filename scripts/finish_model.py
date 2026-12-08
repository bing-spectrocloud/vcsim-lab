#!/usr/bin/env python3
"""Finish a saved model: add what govc object.save leaves out.

    python3 scripts/finish_model.py --env dev

Runs on model/<env> (see vcsim_lab.model):
  * stamps the environment's vCenter version (env.yaml vcsim.version)
    into the saved AboutInfo — vcsim itself always reports 6.5.0;
  * writes the HostStorageSystem objects object.save skips, so
    host.configManager.storageSystem still resolves after -load.

tools/save-model.sh runs this after every save.
"""

from __future__ import annotations

import argparse
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from vcsim_lab import config, model  # noqa: E402


def main() -> int:
    parser = argparse.ArgumentParser(description="Finish a saved vcsim model (version, host storage systems).")
    parser.add_argument("--env", default=config.DEFAULT_ENVIRONMENT, help="environment name (default: default)")
    parser.add_argument("--env-root", default=config.ENVIRONMENTS_DIR, help="environments directory")
    parser.add_argument("--model-dir", default=None, help="model directory (default: model/<env>)")
    args = parser.parse_args()
    try:
        env = config.load_environment(args.env, args.env_root)
        model_dir = args.model_dir or env.model_dir
        model.stamp_version(model_dir, env.vcenter_version)
        storage_systems = model.add_storage_systems(model_dir)
    except (config.ConfigError, model.ModelError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    print(
        f"{model_dir}: reports vCenter {env.vcenter_version} (API {env.vcsim['api_version']}); "
        f"{storage_systems} host storage system(s) added"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
