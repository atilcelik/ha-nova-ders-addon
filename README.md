# Nova Ders Belgeleri (Home Assistant add-on)

xiaozhi.me chatbot'una, Google Drive klasöründeki ders PDF'lerini MCP tool'ları olarak sunar:
`ders_belgelerini_listele`, `ders_sayfasi_oku`, `ders_belgesinde_ara`.

Ayarlar: `token` (xiaozhi MCP endpoint token'ı), `drive_klasoru` ("bağlantıya sahip herkes" paylaşımlı Drive klasör linki).
Yeni PDF eklenince eklentiyi yeniden başlatın.

Yerel test: `python3 nova_ders_mcp/nova_ders_mcp.py --test`
