from app.services.payroll_names import pretty_person_name, split_full_name


def test_split_four_parts():
    assert split_full_name("ANA MARIA GOMEZ PEREZ") == ("ANA", "MARIA", "GOMEZ", "PEREZ")


def test_split_three_parts():
    assert split_full_name("ANA GOMEZ PEREZ") == ("ANA", None, "GOMEZ", "PEREZ")


def test_pretty_upper_keeps_particles():
    assert pretty_person_name("ANA DE LA CRUZ") == "Ana de la Cruz"
