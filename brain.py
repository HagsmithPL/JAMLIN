"""Compatibility import for older sessions."""
if __name__ == "__main__":
    import runpy
    runpy.run_module("jamlin", run_name="__main__")
else:
    import sys, jamlin
    sys.modules[__name__] = jamlin
