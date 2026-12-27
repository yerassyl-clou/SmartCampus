// This read surface and all grade writes share the verified workspace session;
// only exact, feature-owned routes are admitted. No other method/path is widened.
export const gradesEnabled = import.meta.env?.VITE_SMARTCAMPUS_COURSE_GRADES === '1'
export function gradePathAllowed(method,path,uuid){
  const base='/courses/'+uuid+'/grades'
  if(new RegExp('^'+base+'$').test(path))return method==='GET'||method==='PUT'
  return method==='GET' && new RegExp('^'+base+'/suggestions\\?document_id='+uuid+'&locale=(?:en|ru|kk)$').test(path)
}
export function gradeOperations({call,uuid}){
  const base=id=>'/courses/'+uuid(id)+'/grades'
  return {
    getGrades:(courseId,{signal}={})=>call('GET',base(courseId),{signal}),
    saveGrades:(courseId,expectedRevision,draft,{signal,idempotencyKey}={})=>
      call('PUT',base(courseId),{body:{expectedRevision,draft},signal,idempotencyKey}),
    suggestGrades:(courseId,documentId,locale,{signal}={})=>{
      if(!['en','ru','kk'].includes(locale))throw new TypeError('Unknown grade locale')
      return call('GET',base(courseId)+'/suggestions?document_id='+uuid(documentId)+'&locale='+locale,{signal})
    },
  }
}
