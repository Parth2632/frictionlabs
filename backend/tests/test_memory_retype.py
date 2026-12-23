from app.agent.memory import Memory


def test_retyping_one_field_with_new_text_is_caught():
    memory = Memory()
    memory.record(0, "u", 'type "a" into textbox "Name"', True, "ok", "u#2")
    assert not memory.overtyped("u#2")  # correcting a value once is normal
    memory.record(1, "u", 'type "ab" into textbox "Name"', True, "ok", "u#2")
    assert memory.overtyped("u#2")
    assert not memory.overtyped("u#3")  # other fields stay usable
    memory.record(2, "u", 'click button "Continue"', True, "ok")
    assert not memory.overtyped("u#2")  # after submitting, fixing the field is fine again
