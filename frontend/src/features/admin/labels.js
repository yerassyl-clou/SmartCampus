const labels = {
  workspace_id:['Workspace','Рабочее пространство','Жұмыс кеңістігі'],
  release_id:['Release','Релиз','Шығарылым'],
  classification:['Account group','Группа аккаунтов','Аккаунттар тобы'],
  mode:['Mode','Режим','Режим'],
  snapshot_id:['Snapshot ID','ID среза','Есеп ID'],
  observed_from:['Observed since','Начало наблюдений','Бақылау басталған уақыт'],
  window:['Report period','Период отчёта','Есеп кезеңі'],
  download:['Download CSV','Скачать CSV','CSV жүктеп алу'],
  document_uploaded:['Documents uploaded','Загруженные документы','Жүктелген құжаттар'],
  syllabus_uploaded:['Syllabuses uploaded','Загруженные силлабусы','Жүктелген силлабустар'],
  user_messages:['User messages','Сообщения пользователей','Пайдаланушы хабарламалары'],
  assistant_messages:['Assistant messages','Ответы ассистента','Көмекші жауаптары'],
  chat_users:['Chat users','Пользователи чата','Чат пайдаланушылары'],
  daily_active_history:['Daily activity history','История активности по дням','Күнделікті белсенділік тарихы'],
  source:['Source','Источник','Дереккөз'],
  coverage:['Coverage','Покрытие','Қамту'],
  denominator:['Denominator','Знаменатель','Бөлім'],
  limitation:['Limitation','Ограничение','Шектеу'],
  complete:['Complete','Полное','Толық'],
  partial:['Partial','Частичное','Ішінара'],
}

export function reportLabel(locale, t) {
  const index = {ru:1, kk:2}[locale] ?? 0
  return key => labels[key]?.[index] ?? t(key)
}
