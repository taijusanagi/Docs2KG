"""Append command logs to the selected project's output folder."""
from functools import wraps
from inspect import signature
from pathlib import Path

from loguru import logger


def project_logging(function):
    @wraps(function)
    def wrapped(*args, **kwargs):
        from Docs2KG.utils.config import PROJECT_CONFIG

        arguments = signature(function).bind(*args, **kwargs)
        arguments.apply_defaults()
        project_id = arguments.arguments['project_id']
        log_path = Path(PROJECT_CONFIG.data.output_dir) / 'projects' / project_id / 'run.log'
        log_path.parent.mkdir(parents=True, exist_ok=True)
        sink = logger.add(
            log_path, mode='a', encoding='utf-8', level='INFO',
            colorize=False, backtrace=False, diagnose=False,
        )
        try:
            logger.info(f"Starting {function.__name__}; project={project_id}; log={log_path}")
            result = function(*args, **kwargs)
            logger.info(f"Finished {function.__name__}; project={project_id}")
            return result
        except KeyboardInterrupt:
            logger.warning("Run interrupted by user; completed LLM checkpoints remain saved.")
            raise
        except BaseException:
            logger.exception(f"Stopped {function.__name__}; project={project_id}")
            raise
        finally:
            logger.remove(sink)

    return wrapped
