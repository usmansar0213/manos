import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.turns.marketplace_turns import _marketplace_query_from_message, _latest_marketplace_intent_text

msg1 = 'Bantu saya bikin flyer mengajak masyarakat untuk memilah sampah.'
msg2 = (
    'sepeda motor listrik Buka nomor satu. Muy bien Cariin orang mau bekerja terakhir. '
    'Bəli, sağol. Ada di dalam kan? Ada di dalam, Can. Niđe suka. Haiin gitu Beliin saya sepatu Adidas. '
    'Пожалуйста, спасибо Ini saya sepatu Adidas Agenda saya hari ini apa 이 사실을 나는 Hari Selasa besok agendanya apa '
    "What's up, bro Apa kabar, Bapak Nama siapa, Bro Halo, apa kabar Nama siapa? nggak punya nama Belikan saya Belikan saya motor Honda Beat Belikan saya roti"
)
print('query1:', repr(_marketplace_query_from_message(msg1)))
print('latest intent2:', repr(_latest_marketplace_intent_text(msg2)))
print('query2:', repr(_marketplace_query_from_message(msg2)))
