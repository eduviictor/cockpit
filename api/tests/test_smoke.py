import cockpit


class TestPackage:
    def test_should_import(self) -> None:
        assert cockpit.__name__ == "cockpit"
