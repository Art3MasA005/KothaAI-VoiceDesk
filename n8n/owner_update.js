// Both sender and chat must match. Forwarded messages and edited updates never authorize work.
const ownerUser = Number('REPLACE_WITH_OWNER_USER_ID');
const ownerChat = Number('REPLACE_WITH_OWNER_CHAT_ID');
if (!ownerUser || !ownerChat) throw new Error('Owner identity is not configured');
const update = $input.first().json;
const m = update.message;
if (!m || m.from?.id !== ownerUser || m.chat?.id !== ownerChat || m.from?.is_bot ||
    m.forward_origin || m.forward_date || m.forward_from || m.forward_from_chat ||
    typeof m.text !== 'string' || !m.text.trim() || m.text.length > 1000 ||
    !Number.isSafeInteger(update.update_id)) return [];
// A reply can refer to an order only when the quoted message came from this bot, not a
// customer's order-like text. The actual order state is checked again by the backend.
const reply = m.reply_to_message;
// In a private bot chat only this bot sends bot messages. Groups require an explicit ID.
const quoted = m.chat.type === 'private' && reply?.from?.is_bot && !reply.forward_origin &&
    !reply.forward_date && String(reply.text || '').startsWith('New Deshi Bazar order\n')
    ? String(reply.text).match(/Order: (DB-\d{5,8})\b/)?.[1] : null;
return [{json: {
    update_id: update.update_id, sender_id: m.from.id, chat_id: m.chat.id,
    text: m.text.trim(), reply_order_id: quoted || '', forwarded: false, done: false,
}}];
