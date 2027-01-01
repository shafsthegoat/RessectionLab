from scripts.realtime_arrivals import arrivals, summary


def hand(tool='CUSA', progress=None, stopped=None, ring=False):
    return dict(tool=tool, progress=progress, stopped=stopped, ring=ring)


def test_the_answer_is_the_engines_and_not_the_click():
    trace = dict(asks=[dict(kind='bring', at=1000.)], inputs=[dict(inputAt=1000., ms=240.)], answers=[
        dict(at=900., hands=dict(right=hand())),
        dict(at=1012., hands=dict(right=hand(progress='Finding a clear way in…'))),
        dict(at=1070., hands=dict(right=hand(progress='CUSA arriving…', ring=True)))])
    row, = arrivals(trace)
    assert row['answer'] == 'arriving' and row['answerMs'] == 70. and row['ringMs'] == 70. and row['toolMs'] == 240.


def test_a_refusal_is_an_answer_and_an_old_one_is_not():
    old = hand(stopped='There is no clear way')
    trace = dict(asks=[dict(kind='bring', at=1000.), dict(kind='exchange', at=3000., tool='Retractor')], inputs=[], answers=[
        dict(at=900., hands=dict(left=old)),
        dict(at=1020., hands=dict(left=hand(progress='Finding a clear way in…'))),
        dict(at=1080., hands=dict(left=old)),
        dict(at=3040., hands=dict(left=hand(tool='Retractor', progress='Finding a clear way in…')))])
    refused, swapped = arrivals(trace)
    assert refused['answer'] == 'refused' and refused['refusedMs'] == 80. and refused['toolMs'] is None
    assert swapped['answer'] == 'exchanged' and swapped['answerMs'] == 40.
    result = summary([refused, swapped, dict(refused, answer=None, answerMs=None, refusedMs=None)])
    assert result['unanswered'] == 1 and result['refused'] == 1 and result['answerMs']['n'] == 2


def test_a_click_is_timed_from_its_press():
    trace = dict(asks=[dict(kind='exchange', at=1000., tool='Retractor')], inputs=[dict(inputAt=990., kind='exchange', ms=800.), dict(inputAt=995., kind='motion', ms=5.)],
                 answers=[dict(at=900., hands=dict(left=hand())), dict(at=1040., hands=dict(left=hand(tool='Retractor')))])
    row, = arrivals(trace)
    assert row['at'] == 990. and row['answerMs'] == 50. and row['toolMs'] == 800.
