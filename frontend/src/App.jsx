import React from 'react'
import ChatPanel from './components/ChatPanel.jsx'
import DeadlinesPanel from './components/DeadlinesPanel.jsx'
import Icon from './components/Icon.jsx'
import { isMockChat } from './lib/chat.js'

export default function App() {
  return (
    <div className="app-shell">
      <a className="skip-link" href="#question">
        Skip to question input
      </a>
      <aside className="sidebar" aria-label="SmartCampus workspace">
        <a
          className="wordmark"
          href="#main-content"
          aria-label="SmartCampus home"
        >
          <img src="/mark.svg" className="brand-icon" alt=""/>
          <span>SmartCampus</span>
        </a>
        <div className="sidebar-section">

          <nav aria-label="Main navigation">
            <a className="nav-item" href="#main-content" aria-current="page">
              <Icon name="chat" size={19} /> Academic assistant{' '}

            </a>
            <a className="nav-item deadlines-nav" href="#upcoming-deadlines">
              <Icon name="clock" size={19} /> Course deadlines
            </a>
          </nav>
        </div>
        <div className="sidebar-footer">
          <Icon name="shield" size={17} />
          <span>
            Fictional university data
          </span>
        </div>
      </aside>

      <main className="workspace" id="main-content">
        <div className="chat-view">
          <div className="page-heading">
            <div>
              <h1 id="chat-title">Academic assistant</h1>
              <p>Your questions, connected to your course materials.</p>
            </div>
            {isMockChat && (
              <span className="demo-badge">
                <span /> Demo data · Mock mode
              </span>
            )}
          </div>
          <ChatPanel />
          <footer className="workspace-footer">
            SmartCampus helps you find information. Always check the original
            course materials.
          </footer>
        </div>
        <DeadlinesPanel />
      </main>
    </div>
  )
}
