from ryan_tuflow.processors.tuflow import POProcessor

if POProcessor.__name__ != "POProcessor":
    message = "Base API check failed"
    raise SystemExit(message)
