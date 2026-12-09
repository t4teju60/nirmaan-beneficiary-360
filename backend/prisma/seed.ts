import { PrismaClient } from '@prisma/client';
import * as bcrypt from 'bcryptjs';
const db=new PrismaClient();
async function main(){
 const admin=await db.user.upsert({where:{email:'admin@nirmaan.local'},update:{},create:{name:'Nirmaan Central Admin',email:'admin@nirmaan.local',passwordHash:await bcrypt.hash('ChangeMe123!',10),role:'CENTRAL_ADMIN'}});
 const pm=await db.user.upsert({where:{email:'manager@nirmaan.local'},update:{},create:{name:'Program Manager',email:'manager@nirmaan.local',passwordHash:await bcrypt.hash('ChangeMe123!',10),role:'PROGRAM_MANAGER'}});
 const officer=await db.user.upsert({where:{email:'field@nirmaan.local'},update:{},create:{name:'Field Officer',email:'field@nirmaan.local',passwordHash:await bcrypt.hash('ChangeMe123!',10),role:'FIELD_OFFICER'}});
 const school=await db.program.upsert({where:{code:'SCHOOL_ADOPTION'},update:{sortOrder:10},create:{sortOrder:10,code:'SCHOOL_ADOPTION',name:'School Adoption',category:'Education',description:'Academic support, mentoring and school retention.'}});
 const skill=await db.program.upsert({where:{code:'SKILL_DEVELOPMENT'},update:{sortOrder:20},create:{sortOrder:20,code:'SKILL_DEVELOPMENT',name:'Skill Development',category:'Skills',description:'Vocational and employability skills training.'}});
 const hiring=await db.program.upsert({where:{code:'IMPACT_HIRING'},update:{sortOrder:30},create:{sortOrder:30,code:'IMPACT_HIRING',name:'Impact Hiring',category:'Employment',description:'Job readiness, interviews and placement support.'}});
 const project=await db.project.upsert({where:{code:'COMMUNITY_PATHWAYS'},update:{},create:{code:'COMMUNITY_PATHWAYS',name:'Community Pathways Project',description:'Demo project connecting education, skills and employment interventions.'}});
 for(const program of [school,skill,hiring]) await db.projectProgram.upsert({where:{projectId_programId:{projectId:project.id,programId:program.id}},update:{},create:{projectId:project.id,programId:program.id,sortOrder:program.sortOrder}});
 await db.eligibilityRule.upsert({where:{id:'11111111-1111-4111-8111-111111111111'},update:{},create:{id:'11111111-1111-4111-8111-111111111111',programId:skill.id,name:'School-to-skills pathway',description:'Completed school adoption and age 16-25',conditions:{all:[{field:'completedProgram',op:'eq',value:'SCHOOL_ADOPTION'},{field:'age',op:'gte',value:16},{field:'age',op:'lte',value:25},{field:'educationLevel',op:'in',value:['10th Pass','12th Pass','Graduate']}]}}});
 await db.eligibilityRule.upsert({where:{id:'22222222-2222-4222-8222-222222222222'},update:{},create:{id:'22222222-2222-4222-8222-222222222222',programId:hiring.id,name:'Skills-to-employment pathway',description:'Completed skill development and job-ready education',conditions:{all:[{field:'completedProgram',op:'eq',value:'SKILL_DEVELOPMENT'},{field:'age',op:'gte',value:18},{field:'educationLevel',op:'in',value:['12th Pass','Graduate']}]}}});
 const people=[{firstName:'Ananya',lastName:'Rao',externalId:'NIR-LEG-1001',dateOfBirth:new Date('2005-04-12'),gender:'Female',phone:'9000001001',email:'ananya.demo@example.org',location:'Hyderabad',educationLevel:'12th Pass'},{firstName:'Rahul',lastName:'Kumar',externalId:'NIR-LEG-1002',dateOfBirth:new Date('2007-08-20'),gender:'Male',phone:'9000001002',email:'rahul.demo@example.org',location:'Warangal',educationLevel:'10th Pass'},{firstName:'Sana',lastName:'Begum',externalId:'NIR-LEG-1003',dateOfBirth:new Date('2002-01-05'),gender:'Female',phone:'9000001003',email:'sana.demo@example.org',location:'Hyderabad',educationLevel:'Graduate'},{firstName:'Vikram',lastName:'Reddy',externalId:'NIR-LEG-1004',dateOfBirth:new Date('2004-11-02'),gender:'Male',phone:'9000001004',email:'vikram.demo@example.org',location:'Karimnagar',educationLevel:'12th Pass'}];
 for(let i=0;i<people.length;i++){const p=people[i];const b=await db.beneficiary.upsert({where:{externalId:p.externalId},update:{},create:{...p,beneficiaryCode:`NIR-DEMO-${1001+i}`,consentRecorded:true,guardianConsent:i===1,events:{create:{type:'BENEFICIARY_CREATED',title:'Demo beneficiary registered'}}}});
  await db.projectBeneficiary.upsert({where:{projectId_beneficiaryId:{projectId:project.id,beneficiaryId:b.id}},update:{},create:{projectId:project.id,beneficiaryId:b.id}});
  if(i<3){const e=await db.enrollment.upsert({where:{beneficiaryId_programId_projectId:{beneficiaryId:b.id,programId:school.id,projectId:project.id}},update:{},create:{beneficiaryId:b.id,programId:school.id,projectId:project.id,status:'COMPLETED',completionDate:new Date('2025-11-30')}});await db.journeyEvent.upsert({where:{id:`33333333-3333-4333-8333-${String(i+1).padStart(12,'0')}`},update:{enrollmentId:e.id,metadata:{projectId:project.id,projectName:project.name}},create:{id:`33333333-3333-4333-8333-${String(i+1).padStart(12,'0')}`,beneficiaryId:b.id,enrollmentId:e.id,type:'STATUS_CHANGED',title:'School Adoption completed',metadata:{projectId:project.id,projectName:project.name},createdAt:new Date('2025-11-30')}});}
  if(i===0){const e=await db.enrollment.upsert({where:{beneficiaryId_programId_projectId:{beneficiaryId:b.id,programId:skill.id,projectId:project.id}},update:{},create:{beneficiaryId:b.id,programId:skill.id,projectId:project.id,status:'COMPLETED',completionDate:new Date('2026-05-31')}});await db.journeyEvent.upsert({where:{id:'44444444-4444-4444-8444-000000000001'},update:{enrollmentId:e.id,metadata:{projectId:project.id,projectName:project.name}},create:{id:'44444444-4444-4444-8444-000000000001',beneficiaryId:b.id,enrollmentId:e.id,type:'STATUS_CHANGED',title:'Skill Development completed',metadata:{projectId:project.id,projectName:project.name}}});}
 }
 // Seed a visible eligibility review queue with both eligible and follow-up cases.
 // These are demo assessments based on the active rules above, not automatic enrollments.
 const demoAssessments = [
  {
   id: '55555555-5555-4555-8555-000000000001', externalId: 'NIR-LEG-1001', programId: hiring.id,
   status: 'PENDING' as const,
   matchedConditions: [
    { field: 'completedProgram', value: 'SKILL_DEVELOPMENT', matched: true },
    { field: 'age', value: 21, matched: true },
    { field: 'educationLevel', value: '12th Pass', matched: true },
   ],
   missingConditions: [],
   explanation: 'Eligible for Impact Hiring: Skill Development is completed, age is within the configured range, and education meets the rule. Human review is required before enrollment.',
  },
  {
   id: '55555555-5555-4555-8555-000000000002', externalId: 'NIR-LEG-1002', programId: skill.id,
   status: 'PENDING' as const,
   matchedConditions: [
    { field: 'completedProgram', value: 'SCHOOL_ADOPTION', matched: true },
    { field: 'age', value: 19, matched: true },
    { field: 'educationLevel', value: '10th Pass', matched: true },
   ],
   missingConditions: [],
   explanation: 'Eligible for Skill Development: School Adoption is completed and age and education meet the configured criteria. Human review is required before enrollment.',
  },
  {
   id: '55555555-5555-4555-8555-000000000003', externalId: 'NIR-LEG-1003', programId: skill.id,
   status: 'PENDING' as const,
   matchedConditions: [
    { field: 'completedProgram', value: 'SCHOOL_ADOPTION', matched: true },
    { field: 'age', value: 24, matched: true },
    { field: 'educationLevel', value: 'Graduate', matched: true },
   ],
   missingConditions: [],
   explanation: 'Eligible for Skill Development: School Adoption is completed and age and education meet the configured criteria. Human review is required before enrollment.',
  },
  {
   id: '55555555-5555-4555-8555-000000000004', externalId: 'NIR-LEG-1004', programId: skill.id,
   status: 'INCOMPLETE' as const,
   matchedConditions: [
    { field: 'age', value: 22, matched: true },
    { field: 'educationLevel', value: '12th Pass', matched: true },
   ],
   missingConditions: [
    { field: 'completedProgram', value: 'SCHOOL_ADOPTION', matched: false },
   ],
   explanation: 'Follow-up required for Skill Development: age and education meet the configured criteria, but School Adoption completion has not been recorded.',
  },
 ];
 for (const assessment of demoAssessments) {
  const beneficiary = await db.beneficiary.findUnique({ where: { externalId: assessment.externalId } });
  if (!beneficiary) continue;
  await db.eligibilityResult.upsert({
   where: { id: assessment.id },
   update: {
    beneficiaryId: beneficiary.id,
    programId: assessment.programId,
    projectId: project.id,
    matchedConditions: assessment.matchedConditions,
    missingConditions: assessment.missingConditions,
    explanation: assessment.explanation,
    // Preserve a review decision already made by a demo user when reseeding.
   },
   create: {
    id: assessment.id,
    beneficiaryId: beneficiary.id,
    programId: assessment.programId,
    projectId: project.id,
    status: assessment.status,
    matchedConditions: assessment.matchedConditions,
    missingConditions: assessment.missingConditions,
    explanation: assessment.explanation,
   },
  });
 }

 await db.projectUser.upsert({where:{projectId_userId:{projectId:project.id,userId:pm.id}},update:{},create:{projectId:project.id,userId:pm.id}});
 await db.projectUser.upsert({where:{projectId_userId:{projectId:project.id,userId:officer.id}},update:{},create:{projectId:project.id,userId:officer.id}});
 await db.userProgram.upsert({where:{userId_programId:{userId:pm.id,programId:school.id}},update:{},create:{userId:pm.id,programId:school.id}});
 await db.userProgram.upsert({where:{userId_programId:{userId:pm.id,programId:skill.id}},update:{},create:{userId:pm.id,programId:skill.id}});
 await db.userProgram.upsert({where:{userId_programId:{userId:officer.id,programId:school.id}},update:{},create:{userId:officer.id,programId:school.id}});
 console.log('Seeded Nirmaan demo data.');
}
main().finally(()=>db.$disconnect());
