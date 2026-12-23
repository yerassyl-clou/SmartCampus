import React, { useMemo } from 'react'
import { CourseChat } from './WorkspaceChat.jsx'
import { createChatClient } from './chatClient.js'

export default function ServiceCourseChat({ call, ...props }) {
  const client = useMemo(() => createChatClient(call), [call])
  return <CourseChat client={client} {...props}/>
}
