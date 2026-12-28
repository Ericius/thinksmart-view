"""Isolated Muse call tests. No actual service, audio hardware, pairing or network."""
from __future__ import annotations

import asyncio
import json
import os
from pathlib import Path
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import AsyncMock, Mock, patch
import uuid

device = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(device/'system/bin'), str(device/'xiaozhi-client')]
from thinksmart_client import muse_api as api, muse_card_reply as replies, muse_voice, muse_hook_handlers as hooks


class CallChoices(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(patch.multiple(api.rooms, STATE=self.root/'test/room', OWNER=self.root/'owner'))
        api.rooms.OWNER.write_text('a' * 64)
        self.route = api.rooms.save(api.rooms.load(), candidate=str(uuid.uuid4()),
                                    enabled=True, verified=True, called=True)
        self.enterContext(patch.dict(os.environ, THINKSMART_MUSE_INBOX=str(self.root/'box.json'),
                                     THINKSMART_MUSE_SOCK=str(self.root/'peer.sock')))
        self.enterContext(patch.object(api.plugins, 'is_plugin_enabled', return_value=True))
        self.dnd = self.enterContext(patch.object(api._muse_policy(), 'evaluate_dnd',
                                                   return_value={'silent': False}))
        self.player = SimpleNamespace(buffered=lambda: 0, push=Mock(), trim=Mock())
        self.client = SimpleNamespace(audio=SimpleNamespace(mic_level=0,player=self.player),
                                      _speech=AsyncMock(return_value=b'fake'), _clip_sound=lambda x: [bytes(300)])
        self.v = self.client.muse_voice = muse_voice.MuseVoiceManager(self.client)
        self.v._room = self.route
        self.v._state = 'listening'
        self.v._connected_at = 1
        self.v.card_key = 'c' * 24
        self.v.barge_in = AsyncMock()
        self.card = dict(title='练习',body='第 2 题',call_key=self.v.card_key,
                         actions=[dict(id='B',label='乙')])
        self.subscribed, self.messages = [], []
        self.ack_session = self.route.target
        self.receipt = 'mine'
        self.first_stream = None
        self.hold_first = None
        self.first_request = asyncio.Event()
        self.open_delay = 0
        self.sent_before_ready = False
        self.requests = []
        self.tasks = []
        self.enterContext(patch.object(api,'track_bg_task',side_effect=lambda c:self.tasks.append(asyncio.create_task(c))))
        peer = await asyncio.start_unix_server(self.serve, api.sock_path())
        self.addAsyncCleanup(peer.wait_closed)
        self.addCleanup(peer.close)
        self.addCleanup(replies.cancel, self.v)

    async def serve(self, rd, wr):
        try:
            data = json.loads(await rd.readline())
            if data.get('op') == 'subscribe_chat':
                if self.open_delay:
                    await asyncio.sleep(self.open_delay)
                self.subscribed.append(data)
                wr.write(b'{"type":"ready"}\n')
                events = self.first_stream if len(self.subscribed) == 1 else None
                for event in (self.messages if events is None else events):
                    wr.write(json.dumps({'type':'chat_event','event':event}).encode()+b'\n')
            else:
                if self.open_delay:
                    self.sent_before_ready = not self.subscribed
                receipt = self.receipt
                self.requests.append(data)
                if len(self.requests) == 1:
                    self.first_request.set()
                    if self.hold_first:
                        await self.hold_first.wait()
                sid = self.route.reports if data.get('op') == 'fixed_report' else self.ack_session
                wr.write(json.dumps({'ok':True,'result':dict(session_id=sid,message_id=receipt)}).encode()+b'\n')
            await wr.drain()
        finally:
            wr.close()
            await wr.wait_closed()

    def reply(self, text='答对了', kind='message.assistant', **kw):
        p = dict(session_id=self.route.target, message_id='reply', reply_to_message_id=self.receipt, text=text)
        p.update(kw)
        self.messages.append(dict(type='event',event=kind,payload=p))

    async def choose(self, **changes):
        item = api.append_inbox(dict(card={**self.card, **changes}, role='muse', status='card',text='题'))
        rc, data = await hooks.execute_card_action(self.client,item['id'],'B')
        self.assertEqual(rc,200,data)
        await self.finish_answer()

    async def finish_answer(self):
        await asyncio.gather(*self.tasks)
        if self.v._card_reply:
            task = self.v._card_reply.task
            done, _ = await asyncio.wait([task], timeout=2.5)
            self.assertIn(task, done)
            if not task.cancelled():
                task.result()
        self.assertIsNone(self.v._card_reply)

    async def test_tap_goes_to_daily_once_and_not_to_fixed_reports(self):
        self.reply('不读旧消息',reply_to_message_id='old')
        self.reply('不读其他会话',session_id=self.route.reports)
        self.reply('不读无归属',reply_to_message_id=None)
        self.reply('正确',kind='delta.text_append')
        self.reply('',kind='delta.message_done',message_id='assistant-msg-reply',reply_to_message_id=None)
        await self.choose()
        self.assertEqual(len(self.requests), 1)
        self.assertEqual(self.subscribed,[dict(op='subscribe_chat',thinksmart_owner=self.route.owner,
                                               session_id=self.route.target)])
        req = self.requests[0]['request']
        self.assertEqual(req['session_id'], self.route.target)
        self.assertNotIn('wait',req)
        self.assertIn('第 2 题', req['message'])
        self.client._speech.assert_awaited_once_with('正确')
        self.player.push.assert_called_once()
        self.player.trim.assert_not_called()
        self.v.barge_in.assert_not_awaited()
        self.assertEqual(api.read_inbox()[-1]['text'],'正确')
        rc,_ = await api.push_report(self.client,'日报',category='report')
        self.assertEqual(rc,200)
        self.assertEqual(self.requests[-1]['request']['session_id'],self.route.reports)
        self.assertEqual(len(self.subscribed),1)
        self.player.push.assert_called_once()

    async def test_dnd_or_wrong_call_allows_choice_without_audio(self):
        self.reply()
        await self.choose(call_key='d'*24)
        await self.choose(dnd_silent=True)
        self.dnd.return_value = {'silent':True}
        await self.choose()
        self.assertEqual(len(self.requests),3)
        self.assertFalse(self.subscribed)
        self.client._speech.assert_not_awaited()

    async def test_other_chat_or_invalid_ack_never_spoken(self):
        self.reply()
        self.ack_session = self.route.reports
        await self.choose()
        self.client._speech.assert_not_awaited()
        self.v._room = api.rooms.save(self.route, enabled=False)
        self.assertFalse(replies.call_key(self.client))
        self.assertEqual(api.read_inbox(), [])

    async def test_ambiguous_parent_or_intervening_turn_is_silent(self):
        self.reply('可能属于别的消息', parent_message_id='someone-else')
        self.reply('另一个问题', kind='message.user', message_id='another')
        self.reply('过期的答案')
        await self.choose()
        self.client._speech.assert_not_awaited()
        self.player.push.assert_not_called()
        self.assertEqual(len(self.requests), 1)

    async def test_late_tts_cannot_enter_next_call(self):
        self.reply()
        async def change(_):
            self.v.card_key = 'e'*24
            return b'old call'
        self.client._speech.side_effect = change
        await self.choose()
        self.player.push.assert_not_called()

    async def test_no_interrupt_or_mic_pause_when_someone_talks(self):
        self.reply()
        self.v._state = 'speaking'
        async def change():
            await asyncio.sleep(0.75)
            self.v._state = 'listening'
            self.client.audio.mic_level = 0.05
            await asyncio.sleep(0.52)
            self.player.push.assert_not_called()
            self.assertFalse(self.v._uplink_paused)
            self.client.audio.mic_level = 0
        await asyncio.gather(change(),self.choose())
        self.v.barge_in.assert_not_awaited()
        self.player.trim.assert_not_called()
        self.player.push.assert_called_once()

    async def test_account_change_or_quiet_mode_during_synthesis(self):
        self.reply()
        async def change(_):
            self.dnd.return_value = {'silent': True}
            return b'not allowed'
        self.client._speech.side_effect = change
        await self.choose()
        self.player.push.assert_not_called()
        self.dnd.return_value = {'silent': False}
        async def revoke(_):
            api.rooms.OWNER.write_text('b'*64)
            return b'old account'
        self.receipt = 'other-selection'
        self.messages.clear()
        self.reply()
        self.client._speech.side_effect = revoke
        await self.choose()
        self.player.push.assert_not_called()
        self.assertTrue(api.rooms.load().problem)

    async def test_group_boundary_by_call_and_room(self):
        def question(key):
            card = dict(self.card, question_group='set', call_key=key)
            return api.append_inbox(dict(card=card, role='muse', status='card', text='题'))['id']
        old = question('a' * 24)
        new = question(self.v.card_key)
        self.assertNotIn('replaced', api.find_inbox_card(old)['card'])
        shared = api.rooms.save(self.route, enabled=False)
        other = question(self.v.card_key)
        self.assertIsNone(api.find_inbox_card(new))
        self.assertEqual((await hooks.execute_card_action(self.client, new, 'B'))[0], 404)
        api.rooms.save(shared, enabled=True)
        self.assertIsNone(api.find_inbox_card(other))
        self.assertNotIn('replaced', api.find_inbox_card(new)['card'])
        self.assertEqual(self.requests, [])

    async def test_voice_turn_during_synthesis_invalidates_old_feedback(self):
        self.reply()
        async def next_question(_):
            await self.v._handle_ctrl_event(dict(type='user_transcript_delta', text='换一道',
                                                 item_id='new'), self.v._call_gen)
            await self.v._handle_ctrl_event(dict(type='user_transcript_clear', item_id='new'),
                                            self.v._call_gen)
            await asyncio.sleep(0)
            return b'stale'
        self.client._speech.side_effect = next_question
        await self.choose()
        self.assertEqual(len(self.requests), 1)
        self.player.push.assert_not_called()
        self.player.trim.assert_not_called()

    async def test_empty_stream_end_waits_for_matching_final(self):
        self.reply('', kind='delta.message_done')
        self.reply('别的回合', message_id='unrelated', reply_to_message_id='old')
        self.reply('本题答案')
        await self.choose()
        self.client._speech.assert_awaited_once_with('本题答案')
        self.player.push.assert_called_once()

    async def test_action_committed_by_another_writer_is_not_relayed_twice(self):
        item = api.append_inbox(dict(card=self.card, role='muse', status='card', text='题'))
        api.mark_inbox_card_action(item['id'], 'B', '乙', True)
        with patch.object(api, 'find_inbox_card', return_value=item):
            rc, result = await hooks.execute_card_action(self.client, item['id'], 'B')
        await asyncio.gather(*self.tasks)
        self.assertEqual(rc, 200)
        self.assertTrue(result.get('already_handled'))
        self.assertFalse(self.requests)
        self.assertFalse(self.subscribed)

    async def test_new_turn_before_commit_skips_audio_but_keeps_choice(self):
        self.reply()
        item = api.append_inbox(dict(card=self.card, role='muse', status='card', text='题'))
        async with hooks._get_card_action_lock(item['id']):
            tap = asyncio.create_task(hooks.execute_card_action(self.client, item['id'], 'B'))
            await asyncio.sleep(0)
            await self.v._handle_ctrl_event(dict(type='user_transcript_delta', text='下一题',
                                                 item_id='next'), self.v._call_gen)
            await self.v._handle_ctrl_event(dict(type='user_transcript_clear'), self.v._call_gen)
        self.assertEqual((await tap)[0], 200)
        await asyncio.gather(*self.tasks)
        self.assertEqual(len(self.requests), 1)
        self.assertFalse(self.subscribed)
        self.player.push.assert_not_called()

    async def test_rapid_sequence_alternating_admin_and_screen(self):
        # The test peer uses the same receipt ID. Disable call playback in this
        # run and check that each selection reaches exactly its own card.
        self.v._state = 'idle'
        for i in range(12):
            item = api.append_inbox(dict(card={**self.card, 'question_group':'rapid', 'body':f'练习{i}'},
                                         role='muse', status='card', text='题'))
            tap = hooks.execute_card_action
            results = await asyncio.gather(*(tap(self.client, item['id'], 'B', admin=bool((i+k)%2))
                                             for k in range(3)))
            self.assertEqual(sum(bool(res.get('already_handled')) for _, res in results), 2)
            await asyncio.gather(*self.tasks)
            msg = self.requests[-1]['request']
            self.assertEqual(msg['session_id'], self.route.target)
            for token in (item['id'], 'rapid', f'练习{i}'):
                self.assertIn(token, msg['message'])
        self.assertEqual(len(self.requests), 12)
        self.assertFalse(self.subscribed)

    async def test_start_is_the_only_parent_and_draft_is_not_final(self):
        self.reply('', 'delta.message_start')
        self.reply('草稿', display_text_ready=False, reply_to_message_id=None)
        self.reply('正确答案', message_id='assistant-msg-reply', reply_to_message_id=None)
        await self.choose()
        self.client._speech.assert_awaited_once_with('正确答案')
        self.player.push.assert_called_once()

    async def test_withdrawn_draft_or_private_transcript_is_not_spoken(self):
        self.reply('上一版答案', display_text_ready=False)
        self.reply('不公开', display_text='', content='不公开')
        self.reply('', transcript={'messages': [
            {'id':'other', 'role':'assistant','content':[{'type':'text','text':'别题'}]},
            {'id':'assistant-msg-reply','role':'assistant','content':[
                {'type':'text','recipient':'commentary','text':'不应播报'},
                {'type':'text','text':'本题公开答案'}]}]})
        await self.choose()
        self.client._speech.assert_awaited_once_with('本题公开答案')

    async def test_replayed_syllables_and_canonical_completion_only_once(self):
        self.reply('答', 'delta.text_append')
        self.messages[-1]['seq'] = 81
        self.messages.append(self.messages[-1])
        self.reply('对了', 'delta.text_append', reply_to_message_id=None)
        self.messages[-1]['seq'] = 82
        self.reply('', 'delta.message_done', reply_to_message_id=None)
        self.reply('答对了', message_id='assistant-msg-reply')
        await self.choose()
        self.client._speech.assert_awaited_once_with('答对了')
        self.player.push.assert_called_once()

    async def test_superseded_tap_cannot_cancel_newer_feedback_on_slow_save(self):
        tap = hooks.execute_card_action
        def make(body):
            return api.append_inbox(dict(card={**self.card, 'body':body}, role='muse', status='card',text=body))['id']
        old, new = make('先选'), make('后选')
        self.reply('新题')
        async with hooks._get_card_action_lock(old):
            pending = asyncio.create_task(tap(self.client, old, 'B'))
            await asyncio.sleep(0)
            self.assertEqual((await tap(self.client, new, 'B'))[0], 200)
            await asyncio.gather(*self.tasks)
            self.receipt = 'older'
            self.messages.clear()
            self.reply('旧题')
        self.assertEqual((await pending)[0], 200)
        await self.finish_answer()
        self.assertEqual(len(self.requests), 2)
        self.assertEqual(len(self.subscribed), 1)
        self.client._speech.assert_awaited_once_with('新题')
        self.player.push.assert_called_once()

    async def test_slow_subscription_can_still_play_without_resending(self):
        self.open_delay = 0.78
        self.reply()
        await self.choose()
        self.assertTrue(self.sent_before_ready)
        self.assertEqual(len(self.requests), 1)
        self.player.push.assert_called_once()

    async def test_native_call_already_spoke_this_answer_while_synthesizing(self):
        self.reply('答得好！')
        async def voice_first(_):
            await self.v._handle_ctrl_event(dict(type='transcript_done', response_id='native1',
                user_item_id='mine', text='答得好。'), self.v._call_gen)
            return b'duplicate'
        self.client._speech.side_effect = voice_first
        await self.choose()
        await asyncio.gather(*self.v._inbox_tasks)
        self.player.push.assert_not_called()

    async def test_one_loud_sample_does_not_chop_a_clip_but_speech_interrupts(self):
        data = bytes(range(251)) * 48
        self.client._clip_sound = lambda _: [data]
        chunks = []
        def push(block):
            chunks.append(block)
            if len(chunks) == 1:
                self.client.audio.mic_level = 0.04
                asyncio.get_running_loop().call_later(0.018, setattr, self.client.audio, 'mic_level', 0)
        self.player.push.side_effect = push
        self.reply()
        await self.choose()
        self.assertEqual(len(b''.join(chunks)), len(data))
        self.assertEqual(b''.join(chunks), data)
        chunks.clear()
        self.receipt = 'second'
        self.messages.clear()
        self.reply()
        def talk(block):
            chunks.append(block)
            self.client.audio.mic_level = 0.05
        self.player.push.side_effect = talk
        await self.choose()
        self.assertEqual(len(chunks), 1)
        self.player.trim.assert_not_called()

    async def test_repeated_ack_cannot_replay_in_the_same_call(self):
        self.reply('第一次')
        await self.choose()
        await self.choose()
        self.assertEqual(len(self.requests), 2)
        self.client._speech.assert_awaited_once_with('第一次')
        self.player.push.assert_called_once()

    async def test_consecutive_calls_to_player_from_both_surfaces(self):
        expected = []
        self.client._speech.side_effect = lambda text: text.encode()
        self.client._clip_sound = lambda data: [data]
        for i in range(12):
            self.receipt = f'tap-{i}'
            # Alternate identical valid verdicts and unique explanations.
            text = '正确！' if i % 4 < 2 else f'本题结果{i}'
            expected.append(text)
            self.messages.clear()
            self.reply('', 'message.user', message_id=f'tap-{i-1}')
            self.reply('', 'message.user', message_id=self.receipt)
            self.reply('上题回复', reply_to_message_id=f'tap-{i-1}', message_id='prev')
            self.reply('固定汇报', session_id=self.route.reports)
            self.reply('', 'delta.message_start', message_id=f'answer-{i}')
            self.reply('未定稿', display_text_ready=False, message_id=f'answer-{i}')
            self.reply(text, reply_to_message_id=None, message_id=f'assistant-msg-answer-{i}')
            self.messages.append(self.messages[-1])
            item = api.append_inbox(dict(card={**self.card, 'question_group':'set', 'body':str(i)},
                                         role='muse', status='card', text='题'))
            results = await asyncio.gather(*(hooks.execute_card_action(
                self.client, item['id'], 'B', admin=bool((i+k)%2)) for k in range(3)))
            self.assertEqual(sum(bool(res.get('already_handled')) for _, res in results), 2)
            await self.finish_answer()
            self.assertEqual([c.args[0].decode() for c in self.player.push.call_args_list], expected)
        self.assertEqual(self.client._speech.await_count, 12)
        self.assertEqual(len(self.requests), 12)
        self.assertEqual(len(self.subscribed), 12)
        self.player.trim.assert_not_called()

    async def test_next_question_while_relay_is_waiting_blocks_old_voice(self):
        self.reply('旧题')
        old = api.append_inbox(dict(card={**self.card, 'question_group':'set'},
                                    role='muse', status='card', text='旧题'))
        delayed = []
        with patch.object(api, 'track_bg_task', side_effect=delayed.append):
            status, _ = await hooks.execute_card_action(self.client, old['id'], 'B')
        self.assertEqual(status, 200)
        api.append_inbox(dict(card={**self.card, 'question_group':'set', 'body':'新题'},
                              role='muse', status='card', text='新题'))
        await asyncio.gather(*delayed)
        await self.finish_answer()
        self.assertEqual(len(self.requests), 1)
        self.player.push.assert_not_called()

    async def test_identical_unrelated_native_verdict_does_not_steal_this_turn(self):
        self.reply('正确')
        async def earlier(_):
            await self.v._handle_ctrl_event(dict(type='transcript_done', response_id='native2',
                user_item_id='other', text='正确'), self.v._call_gen)
            return b'correct'
        self.client._speech.side_effect = earlier
        await self.choose()
        await asyncio.gather(*self.v._inbox_tasks)
        self.player.push.assert_called_once()

    async def test_user_event_replay_cannot_reopen_finished_turn(self):
        self.reply('', 'message.user', message_id='mine')
        self.messages[-1]['seq'] = 70
        self.reply('', 'message.user', message_id='later')
        self.messages[-1]['seq'] = 71
        self.messages.append(self.messages[0])
        self.reply('旧题反馈')
        await self.choose()
        self.client._speech.assert_not_awaited()

    async def test_earlier_user_row_arriving_late_and_deltas_out_of_order(self):
        self.reply('', 'message.user', message_id='mine')
        self.messages[-1]['seq'] = 70
        self.reply('', 'message.user', message_id='earlier')
        self.messages[-1]['seq'] = 69
        for part, seq in [('二', 3), ('一', 2), ('二', 3)]:
            self.reply(part, 'delta.text_append')
            self.messages[-1]['seq'] = seq
        self.reply('', 'delta.message_done', reply_to_message_id=None)
        await self.choose()
        self.client._speech.assert_awaited_once_with('一二')
        self.player.push.assert_called_once()

    async def test_low_level_flush_stops_pending_playback(self):
        self.reply()
        async def flushed(_):
            reader = asyncio.StreamReader()
            reader.feed_data(muse_voice.pack_frame(muse_voice.FRAME_FLUSH))
            reader.feed_eof()
            await self.v._pump_downlink(reader, self.v._call_gen)
            return b'cancelled'
        self.client._speech.side_effect = flushed
        await self.choose()
        self.client._speech.assert_awaited_once()
        self.player.push.assert_not_called()

    async def test_previous_asr_correction_keeps_current_card_playing(self):
        self.reply()
        event = dict(type='user_transcript_done', item_id='question', text='开始答题')
        await self.v._handle_ctrl_event(event, self.v._call_gen)
        async def correct(_):
            await self.v._handle_ctrl_event(dict(event, text='开始答题。'), self.v._call_gen)
            return b'current'
        self.client._speech.side_effect = correct
        await self.choose()
        await asyncio.gather(*self.v._inbox_tasks)
        self.assertEqual(self.v._committed_user_items['question'], '开始答题。')
        self.player.push.assert_called_once()

    async def test_muted_tap_cannot_turn_audible_while_waiting_for_save(self):
        self.reply()
        item = api.append_inbox(dict(card=self.card, role='muse', status='card', text='题'))
        await self.v.set_muted(True)
        async with hooks._get_card_action_lock(item['id']):
            tap = asyncio.create_task(hooks.execute_card_action(self.client, item['id'], 'B'))
            await asyncio.sleep(0)
            await self.v.set_muted(False)
        self.assertEqual((await tap)[0], 200)
        await self.finish_answer()
        self.assertEqual(len(self.requests), 1)
        self.assertFalse(self.subscribed)
        self.player.push.assert_not_called()

    async def test_old_asr_delta_cannot_cancel_or_clobber_the_next_answer(self):
        async def send(kind, text):
            await self.v._handle_ctrl_event(dict(type='user_transcript_' + kind, item_id='past',
                                                 text=text), self.v._call_gen)
        await send('done', '换一道')
        async def replay(_):
            await send('delta', '换')
            await send('done', '换一道。')
            return b'correct'
        self.reply()
        self.client._speech.side_effect = replay
        await self.choose()
        await asyncio.gather(*self.v._inbox_tasks)
        self.assertEqual(self.v._committed_user_items['past'], '换一道。')
        self.assertEqual(self.v._user_live_text, '')
        self.player.push.assert_called_once()

    async def test_long_verdict_already_spoken_is_not_read_again_as_an_excerpt(self):
        text = '这道题答对了。' * 20
        self.reply(text)
        async def heard(_):
            await self.v._handle_ctrl_event(dict(type='transcript_done', user_item_id=self.receipt,
                                                  response_id='voice', text=text), self.v._call_gen)
            return b'no repeat'
        self.client._speech.side_effect = heard
        await self.choose()
        await asyncio.gather(*self.v._inbox_tasks)
        self.player.push.assert_not_called()

    async def test_stream_recovers_by_receipt_without_resending_choice(self):
        self.reply('不完整', kind='delta.text_append')
        self.first_stream = self.messages
        self.messages = []
        self.reply('其他对话', session_id=self.route.reports)
        self.reply('上道题', message_id='other', reply_to_message_id='old')
        self.reply('', kind='delta.message_done', reply_to_message_id=None)
        self.reply('完整答案', message_id='assistant-msg-reply', reply_to_message_id=None)
        await self.choose()
        self.assertEqual(len(self.requests), 1)
        self.assertEqual(len(self.subscribed), 2)
        self.assertEqual(self.subscribed[0], self.subscribed[1])
        self.client._speech.assert_awaited_once_with('完整答案')
        self.player.push.assert_called_once()

    async def test_reconnect_is_bounded_and_does_not_guess_an_unbound_answer(self):
        self.first_stream = []
        self.reply('无关消息', reply_to_message_id=None)
        await self.choose()
        self.assertEqual(len(self.requests), 1)
        self.assertEqual(len(self.subscribed), 2)
        self.player.push.assert_not_called()

    async def test_delayed_open_keeps_original_send_deadline(self):
        self.open_delay = 2.12
        self.reply()
        await self.choose()
        self.assertTrue(self.sent_before_ready)
        self.assertEqual(len(self.requests), 1)
        self.player.push.assert_called_once()

    async def test_fixed_report_waiting_on_network_does_not_serialize_choices(self):
        self.reply()
        self.hold_first = asyncio.Event()
        slow = asyncio.create_task(api.push_report(self.client, '晚报', category='report'))
        try:
            await asyncio.wait_for(self.first_request.wait(), 2)
            await self.choose()
            self.assertFalse(slow.done())
            self.assertEqual(len(self.requests), 2)
            self.assertEqual(self.requests[-1]['request']['session_id'], self.route.target)
            self.player.push.assert_called_once()
        finally:
            self.hold_first.set()
            await slow

    async def test_old_selection_delayed_over_two_seconds_keeps_latest_answer(self):
        self.hold_first = asyncio.Event()
        self.receipt = 'old'
        first = api.append_inbox(dict(card=self.card, role='muse', status='card', text='题一'))
        self.assertEqual((await hooks.execute_card_action(self.client, first['id'], 'B'))[0], 200)
        await asyncio.wait_for(self.first_request.wait(), 2)
        self.receipt = 'new'
        self.reply('旧题', reply_to_message_id='old', message_id='first')
        self.reply('新题')
        asyncio.get_running_loop().call_later(2.28, self.hold_first.set)
        await self.choose(body='题二')
        self.assertEqual(len(self.requests), 2)
        self.client._speech.assert_awaited_once_with('新题')
        self.player.push.assert_called_once()

    async def test_transient_synthesis_error_retries_only_audio(self):
        self.reply()
        self.client._speech.side_effect = [None, b'clip']
        await self.choose()
        self.assertEqual(len(self.requests), 1)
        self.assertEqual(len(self.subscribed), 1)
        self.player.push.assert_called_once()

    async def test_late_ack_from_interrupted_question_cannot_authorize_second_question(self):
        self.hold_first = asyncio.Event()
        old = api.append_inbox(dict(card=self.card, role='muse', status='card', text='旧题'))
        await hooks.execute_card_action(self.client, old['id'], 'B')
        await asyncio.wait_for(self.first_request.wait(), 2)
        await muse_voice.MuseVoiceManager.barge_in(self.v)
        self.hold_first.set()
        await self.finish_answer()
        # Duplicate receipt on a new connection. The old answer must never
        # be rebound just because the original listener was already gone.
        self.reply('属于旧题')
        await self.choose(body='下一题')
        self.assertEqual(len(self.requests), 2)
        self.client._speech.assert_not_awaited()
        self.player.push.assert_not_called()

    async def test_known_previous_receipt_replayed_after_new_user_row(self):
        self.hold_first = asyncio.Event()
        old = api.append_inbox(dict(card=self.card, role='muse', status='card', text='旧题'))
        await hooks.execute_card_action(self.client, old['id'], 'B')
        await asyncio.wait_for(self.first_request.wait(), 2)
        self.receipt = 'next'
        self.reply('', kind='message.user', message_id='next')
        self.reply('', kind='message.user', message_id='mine')
        self.reply('过期的语音', message_id='previous', reply_to_message_id='mine')
        self.reply('下一题的反馈')
        asyncio.get_running_loop().call_later(0.15, self.hold_first.set)
        await self.choose(body='下一题')
        self.assertEqual(len(self.requests), 2)
        self.client._speech.assert_awaited_once_with('下一题的反馈')
        self.player.push.assert_called_once()

    async def test_retry_will_not_reopen_audio_after_barge_in(self):
        self.reply()
        async def failed(_):
            asyncio.get_running_loop().call_later(0.03, self.v._new_card_turn)
            return None
        self.client._speech.side_effect = failed
        await self.choose()
        self.client._speech.assert_awaited_once()
        self.player.push.assert_not_called()
        self.assertEqual(len(self.requests), 1)

    async def test_barge_during_active_output_and_new_selection(self):
        self.reply('中断前')
        frames = []
        self.client._clip_sound = lambda data: [data * 5000]
        self.client._speech.side_effect = lambda text: b'a' if text == '中断前' else b'b'
        interruption = None
        def push(chunk):
            nonlocal interruption
            frames.append(chunk)
            if len(frames) == 1:
                interruption = asyncio.create_task(muse_voice.MuseVoiceManager.barge_in(self.v))
        self.player.push.side_effect = push
        self.player.buffered = lambda: 0.05 if frames and self.receipt == 'mine' else 0
        await self.choose()
        await interruption
        self.assertEqual(len(frames), 1)
        self.assertLessEqual(len(frames[0]), muse_voice.OUT_SAMPLE_RATE // 50)
        self.receipt = 'next'
        self.messages.clear()
        self.reply('中断后')
        await self.choose()
        self.assertEqual(b''.join(frames[1:]), b'b' * 5000)
        self.assertEqual(len(self.requests), 2)

    async def test_lost_receipt_never_turns_into_an_assumed_success_or_a_second_send(self):
        self.reply('没有确认归属')
        with patch.object(api, '_unix_ndjson_request', side_effect=TimeoutError) as send:
            await self.choose()
        send.assert_called_once()
        self.assertFalse(self.v._card_receipts)
        self.client._speech.assert_not_awaited()
        self.player.push.assert_not_called()

    async def test_inflight_ack_after_new_call_cannot_enter_its_receipt_set(self):
        self.hold_first = asyncio.Event()
        first = api.append_inbox(dict(card=self.card, role='muse', status='card', text='题'))
        await hooks.execute_card_action(self.client, first['id'], 'B')
        await asyncio.wait_for(self.first_request.wait(), 2)
        self.v._new_card_turn()
        self.v.card_key = 'f' * 24
        self.hold_first.set()
        await self.finish_answer()
        self.assertFalse(self.v._card_receipts)
        self.reply('新通话')
        await self.choose(call_key=self.v.card_key)
        self.client._speech.assert_awaited_once_with('新通话')
        self.player.push.assert_called_once()

    async def test_transport_loss_during_account_change_never_reopens(self):
        self.first_stream = []
        self.reply('上一账号')
        original = replies.Answer._record
        async def switch_on_eof(reader):
            try:
                return await original(reader)
            except EOFError:
                api.rooms.OWNER.write_text('d' * 64)
                raise
        with patch.object(replies.Answer, '_record', staticmethod(switch_on_eof)):
            await self.choose()
        self.assertTrue(api.rooms.load().problem)
        self.assertEqual(len(self.subscribed), 1)
        self.assertEqual(len(self.requests), 1)
        self.player.push.assert_not_called()

    async def test_hangup_cancels_unresolved_answer(self):
        self.reply()
        ans = await replies.Answer.prepare(self.client,self.card)
        self.assertIsNotNone(ans)
        self.v._state = 'idle'
        await self.v.stop('test')
        await asyncio.gather(ans.task, return_exceptions=True)
        self.assertIsNone(self.v._card_reply)
        self.assertTrue(ans.task.cancelled())
        self.player.push.assert_not_called()
