# Реестр приёмки на 8174226

Сверены [требования V2](https://github.com/yerassyl-clou/SmartCampus/blob/8174226735084d4f580f67bedda1d3904d48d0b7/docs/final-exam/AGENT_PLAYBOOK.md#L106-L144), [маршруты](https://github.com/yerassyl-clou/SmartCampus/blob/8174226735084d4f580f67bedda1d3904d48d0b7/frontend/src/app/v2Routes.js) и 12 карточек ClickUp через чтение задачи. Статус карточки относится к работе команды. Наличие компонента подтверждает только реализацию интерфейса в исходниках. Для всех строк ниже работа в production и принадлежность исключительно Preview **не подтверждены этим обзором**. Результаты фактических прогонов учитываются отдельно в матрице среды.

| Must | Что обещано | Что видно в коде и что проверить |
|---|---|---|
| US01 | Синтетический гостевой курс, материал, сроки и чат | [Демо](https://github.com/yerassyl-clou/SmartCampus/blob/8174226735084d4f580f67bedda1d3904d48d0b7/frontend/src/features/demo/Demo.jsx). Проверить маркировку, отсутствие записи, переход к регистрации и доступность повтора при недоступном AI. |
| US02 | Google, согласие, повторная сессия, выход | [Авторизация](https://github.com/yerassyl-clou/SmartCampus/blob/8174226735084d4f580f67bedda1d3904d48d0b7/frontend/src/features/auth/WorkspaceAuth.jsx). Проверить возврат в курс, новую вкладку, перезагрузку, отзыв доступа и повторный вход. |
| US03 | До 10 своих курсов, создание, переименование и удаление | [Курсы](https://github.com/yerassyl-clou/SmartCampus/blob/8174226735084d4f580f67bedda1d3904d48d0b7/frontend/src/features/courses/ServiceWorkspace.jsx). Нужны сохранность после выхода и изоляция двух тестовых пользователей. |
| US04 | PDF/DOCX до 10 000 000 байт, дубликаты, обработка, ошибки, повтор и удаление | [Загрузка](https://github.com/yerassyl-clou/SmartCampus/blob/8174226735084d4f580f67bedda1d3904d48d0b7/frontend/src/features/documents/ServiceUpload.jsx) и [список](https://github.com/yerassyl-clou/SmartCampus/blob/8174226735084d4f580f67bedda1d3904d48d0b7/frontend/src/features/documents/ServiceCourseDocuments.jsx). Проверить возобновление, зависание, качество сканов, удаление производных данных и доступность выдержки после очистки оригинала. |
| US05 | Отдельные беседы внутри курса, контекст, ответы RU/EN/KK, цитаты и история | [Чат](https://github.com/yerassyl-clou/SmartCampus/blob/8174226735084d4f580f67bedda1d3904d48d0b7/frontend/src/features/chat/WorkspaceChat.jsx). После входа заново открыть историю и каждую ссылку. Развести недостаток данных, ошибку провайдера и лимит. |
| US06 | Задания, сроки, сегодня, просрочено, предстоящие, выполнено | [Список и действия](https://github.com/yerassyl-clou/SmartCampus/blob/8174226735084d4f580f67bedda1d3904d48d0b7/frontend/src/features/courses/ServiceWorkspace.jsx#L380-L406) включают повтор и возврат в работу. [Кандидаты](https://github.com/yerassyl-clou/SmartCampus/blob/8174226735084d4f580f67bedda1d3904d48d0b7/frontend/src/features/documents/ServiceCourseDocuments.jsx#L156-L176) показывают источник, отклонение и подтверждение только с датой. Проверить смену суток Алматы и отсутствие автоматического назначения по номеру недели. |
| US07 | Приватность, профиль, отзыв согласия и удаление аккаунта | [Профиль](https://github.com/yerassyl-clou/SmartCampus/blob/8174226735084d4f580f67bedda1d3904d48d0b7/frontend/src/features/auth/Profile.jsx) и [управление](https://github.com/yerassyl-clou/SmartCampus/blob/8174226735084d4f580f67bedda1d3904d48d0b7/frontend/src/features/auth/AccountControls.jsx#L38-L74). Удаление зависит от роли и accountCleanup. Нужна отдельная проверка доступности и завершения очистки в изоляции. |
| US08 | Адаптивность, клавиатура, тема, локализация и сохранение настроек | [Оболочка](https://github.com/yerassyl-clou/SmartCampus/blob/8174226735084d4f580f67bedda1d3904d48d0b7/frontend/src/app/Shell.jsx), [переводы](https://github.com/yerassyl-clou/SmartCampus/blob/8174226735084d4f580f67bedda1d3904d48d0b7/frontend/src/i18n/copy.js). Проверить фокус, пустые состояния, ожидание, ошибки, запрет, успешные действия на каждой ширине и языке. |
| US09 | Роли, фильтры, агрегаты, выгрузка, разделение тестового и реального использования | [Отчёт и два варианта CSV](https://github.com/yerassyl-clou/SmartCampus/blob/8174226735084d4f580f67bedda1d3904d48d0b7/frontend/src/features/admin/AdminReport.jsx). Проверить имя, нулевые строки, файлы, сообщения и попытки Groq на фиксированном разрешённом срезе. Сравнить SQL, API, экран и CSV без копирования личных данных. |

## Границы и риски

- US10 относит поиск по всем своим курсам к желательным функциям. US11 оставляет общие ответы и обратную связь опциональными. US12 переносит интеграцию Teams, полный календарь, уведомления, OCR, мобильное приложение и PWA. В V2 есть маршрут сроков. Отдельного маршрута календаря нет, что само по себе не исключает встроенный календарь. Сканы и календарь остаются в текущей приёмке по прямому запросу.
- Риск для запуска высок при неверной разбалловке ITPM, подмене ECTS пререквизитами, потере части вопроса Web Programming и смешении номера темы с неделей. Студент получает неверный план работы даже при открывающейся ссылке. Повторно принять только при совпадении всех частей, чисел и страниц с эталоном. Для конфликта показать расхождение, для отсутствующего факта явно сообщить об этом. Ready подтверждает только этап обработки.
- По [правилам пилота](https://github.com/yerassyl-clou/SmartCampus/blob/8174226735084d4f580f67bedda1d3904d48d0b7/docs/final-exam/AGENT_PLAYBOOK.md#L272-L283) регистрация, активность и активация имеют разные основания. Для активации требуется цепочка от курса через готовый документ до обоснованного ответа или сохранённого срока. Обычное сообщение, локальный ответ и расход провайдера сверять раздельно по [анализу API](code.md). Ошибка классификации исказит решение о масштабировании.
- [Срез 14 декабря](https://github.com/yerassyl-clou/SmartCampus/blob/8174226735084d4f580f67bedda1d3904d48d0b7/docs/final-exam/pilot/METRICS_RUNBOOK.md#L1-L21) фиксировал demo_only и отсутствие живых метрик. На текущем SHA уже видны элементы отчёта. Старый срез и закрытая карточка отчётности не подтверждают доступность отчёта или корректность цифр сейчас. Исторические результаты FINAL-14 относятся к прежней сборке. Нужны одна версия UI/API/БД, подтверждённые права, изоляция, мониторинг и проверка восстановления.

## Состояние работ в ClickUp

- FINAL-05 Prepare $0 deployment, OAuth and release authority — в работе
- FINAL-06 Build the localized shell, auth and guest demo — закрыта
- FINAL-07 Implement bounded direct upload and document ingestion — закрыта
- FINAL-08 Implement the serverless API and personal workspace CRUD — в работе
- FINAL-09 Implement retrieval, usage ledgers and safe deletion — закрыта
- FINAL-10 Build course, document and deadline workflows — в работе
- FINAL-11 Implement grounded Groq conversations and deadline suggestions — в работе
- FINAL-12 Integrate chat history, analytics UI and visual QA — в работе
- FINAL-13 Integrate an isolated cloud candidate and rehearse rollback — в работе
- FINAL-14 Qualify the integrated candidate and document technical risks — в работе
- FINAL-17 Publish the verified public release mode — в работе
- FINAL-18 Verify dashboard metrics and freeze pilot evidence — закрыта
