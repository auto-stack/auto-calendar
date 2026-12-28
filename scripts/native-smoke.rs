// Exercise the same native messages, view logic and repository as the window.
// The process runs only this check. No user calendar is opened or modified.
fn calendar_self_check() -> auto_ui_runtime::ui::AppResult<()> {
    let parent = std::env::temp_dir();
    let data = parent.join(format!(
        "auto-calendar-check-{}-{}",
        std::process::id(),
        std::time::SystemTime::now().duration_since(std::time::UNIX_EPOCH)?.as_nanos()
    ));
    std::fs::create_dir(&data)?;
    std::env::remove_var("WORK_ITEMS_FP_CRED");
    std::env::set_var("AUTO_CALENDAR_DATA", &data);
    std::env::set_var("AUTO_CALENDAR_TEST_MODE", "1");
    std::env::set_var("AUTO_CALENDAR_FAKE_DATE", "2028-02-29");
    std::env::set_var("AUTO_CALENDAR_FAKE_TIME", "08:30");
    let mut app = App::new();
    assert_eq!(app.store.today_ymd, 20280229);
    assert_eq!(app.store.selected_date, "2028-02-29");
    assert_eq!(app.month_cells().len(), 42);
    assert!(app.store.store_err.is_empty(), "{}", app.store.store_err);
    assert!(app.store.day_events.is_empty());
    app.on(AppMsg::NextMonth);
    assert_eq!(app.store.month, 3);
    app.on(AppMsg::Today);
    assert_eq!(app.store.month, 2);
    app.on(AppMsg::OpenCreate);
    assert!(app.dispatch_named("FormTitle", Some("日历自检")));
    app.on(AppMsg::SaveForm);
    assert!(!app.store.form_open, "{}", app.store.store_err);
    assert_eq!(app.visible_day_events().len(), 1);
    assert_eq!(app.visible_day_events()[0]["title"], "日历自检");
    for mode in ["month", "week", "day", "agenda", "year"] {
        app.on(AppMsg::SetView(mode.into()));
        assert_eq!(app.store.view_mode, mode);
        assert!(!matches!(app.view(), View::Empty));
        if mode == "agenda" {
            assert_eq!(app.visible_agenda_events().len(), 1);
        } else if mode == "year" {
            assert_eq!(app.year_months().len(), 12);
        }
    }
    let mut app = App::new();
    let event = app.store.day_events[0].clone();
    app.on(AppMsg::OpenEdit(
        event.id.clone(), app.store.store_rev, event.title, event.start, event.end, event.notes
    ));
    assert!(app.dispatch_named("FormTitle", Some("已更新")));
    app.on(AppMsg::SaveForm);
    assert_eq!(app.store.day_events[0].title, "已更新");
    app.on(AppMsg::DeleteEvent(event.id, app.store.store_rev));
    assert!(App::new().store.day_events.is_empty());
    if data.canonicalize()?.parent() == Some(parent.canonicalize()?.as_path()) {
        std::fs::remove_dir_all(&data)?;
    }
    println!("PASS AutoCalendar native UI, leap day, navigation, five views, create/reload/update/delete");
    Ok(())
}
