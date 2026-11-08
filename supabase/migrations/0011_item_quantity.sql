-- Agent quantity edits still use a verified session and the existing two-step commit.
alter table pending_actions drop constraint pending_actions_action_type_check;
alter table pending_actions add constraint pending_actions_action_type_check
  check (action_type in ('confirm_cod', 'cancel_order', 'change_address', 'change_item_quantity'));
