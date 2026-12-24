import {after,before,test} from 'node:test'
import assert from 'node:assert/strict'
import React from 'react'
import {renderToStaticMarkup} from 'react-dom/server'
import {createServer} from 'vite'

let server,Answer
before(async()=>{
  server=await createServer({configFile:false,envFile:false,logLevel:'error',server:{middlewareMode:true,watch:null,hmr:false},
    optimizeDeps:{noDiscovery:true,include:[]}})
  ;({AnswerText:Answer}=await server.ssrLoadModule('/src/features/chat/ChatV3.jsx'))
})
after(async()=>{await server?.close()})
const render=text=>renderToStaticMarkup(React.createElement(Answer,{text,lang:'en'}))

test('chat presentation preserves precise text and source indices as text; arbitrary markup and links are not activated',()=>{
  const html=render('**Lab:** 64%, not 4% [2].\n\n<em>literal text</em> and [the handout](https://invalid.example)')
  assert.match(html,/<b>Lab:<\/b> 64%, not 4% \[2\]\./)
  assert.match(html,/&lt;em&gt;literal text&lt;\/em&gt;/)
  assert.doesNotMatch(html,/<em>|<a\s|<img\s/)
  assert.match(html,/\[the handout\]/)
})

test('headings, numbered steps and table headers remain semantic, without changing numbers or citation labels',()=>{
  const html=render('### Assessment\n3. Midterm [1]\n6. Final [2]\n\nItem | Weight\n--- | ---\nMidterm [1] | 35%\nFinal [2] | 40%')
  for(const value of ['<h3>Assessment</h3>','<li value="3">Midterm [1]</li>','<li value="6">Final [2]</li>',
    '<th scope="col">Weight</th>','<td>35%</td>','<td>40%</td>']) assert.ok(html.includes(value),value)
})
