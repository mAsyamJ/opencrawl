import asyncio
import platform
import warnings

from .main import main

if __name__ == '__main__':
    if platform.system() == 'Windows':
        # This mitigates a warning raised by curl-cffi.
        warnings.warn(
            message=('curl-cffi suggests using WindowsSelectorEventLoopPolicy, but this conflicts with Playwright. '
                     'Ignore the curl-cffi warning.'),
            category=UserWarning,
            stacklevel=2,
        )

    asyncio.run(main())
